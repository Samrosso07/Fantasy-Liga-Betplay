# Reglas de equipos, ligas y transferencias — Fantasy Liga BetPlay

Versión 1.0 · Fase 3 del MVP. Complementa a `reglas_puntaje.md` (que define
cómo se puntúa un jugador por partido). Este documento define cómo un
usuario arma su equipo, cómo funcionan las ligas privadas entre amigos, y
cómo se calcula la tabla de posiciones — la lógica de negocio, sin interfaz
(eso es la Fase 4).

## 1. Plantilla

Cada usuario arma una plantilla de **15 jugadores**:

| Posición | Cantidad |
|---|---:|
| Portero (POR) | 2 |
| Defensa (DEF) | 5 |
| Mediocampista (MED) | 5 |
| Delantero (DEL) | 3 |

**Máximo 3 jugadores del mismo equipo real** por plantilla — evita que alguien arme el equipo con medio Nacional o medio Millonarios y fuerza a diversificar, igual que en FPL.

## 2. Presupuesto y precios

Presupuesto por plantilla: **1000** (unidad ficticia, sin nombre asignado todavía — se define en la Fase 4 junto con el resto de la identidad visual).

ESPN no expone valores de mercado (confirmado en la Fase 0). El precio de cada jugador se genera a partir de sus **puntos de fantasy acumulados en la temporada actual** — es lo único que tenemos, y es honesto: un jugador que ha rendido bien cuesta más.

### 2.1 Fórmula

```
precio = piso[posición] + min(1, puntos_temporada / referencia[posición]) × (techo[posición] − piso[posición])
```
redondeado al múltiplo de 5 más cercano. `puntos_temporada` se toma en 0 si es negativo (puede pasar: tarjetas/autogoles).

| Posición | Piso | Techo | Referencia |
|---|---:|---:|---:|
| POR | 40 | 90 | 34 |
| DEF | 40 | 110 | 54 |
| MED | 45 | 130 | 48 |
| DEL | 50 | 140 | 27 |

`referencia` es, a propósito, un poco más alto que el máximo de puntos observado hoy en cada posición (~15-20%) — así el mejor jugador de la liga no toca el techo absoluto todavía y el modelo tiene margen para reflejar que sigue mejorando conforme avanza la temporada, en vez de aplanarse en el techo desde ya.

`[Confirmado con datos reales]`: esta fórmula se calibró y probó contra los puntos reales de las 7 jornadas ya jugadas del Clausura 2026 (708 apariciones). Resultado: una plantilla de 15 jugadores de precio mediano cuesta 750 de los 1000 disponibles — deja margen real para elegir entre "equipo parejo" y "apostarle fuerte a 2-3 estrellas", que es la tensión que hace interesante un fantasy. Un jugador sin minutos jugados en la temporada (reserva, lesionado) queda al piso de su posición.

### 2.2 Sobre el carácter fijo del precio (simplificación del MVP)

El precio se calcula **una vez** a partir del estado actual de la base de datos (`pricing.generate_prices`), no cambia solo después de cada jornada. Recalcularlo es una acción explícita del operador (correr el script de nuevo), no algo automático. Un fantasy real (incluido el competidor encontrado en la Fase 0, Copita del Barrio) suele tener "precios dinámicos" que subo/bajan solos partido a partido — se deja fuera del MVP a propósito: ese comportamiento introduce mucha complejidad (¿cuánto sube un buen partido? ¿se puede vender por más de lo que costó?) que no aporta a validar si la idea central del juego gusta.

## 3. Alineación titular por jornada

De los 15 jugadores de la plantilla, el usuario elige **11 titulares** antes de que cierre la jornada (ver sección 5), con las mismas reglas de formación que FPL:

- Exactamente 1 portero.
- Entre 3 y 5 defensas.
- Entre 2 y 5 mediocampistas.
- Entre 1 y 3 delanteros.
- (La suma siempre da 11: 1 + entre 3-5 + entre 2-5 + entre 1-3, con al menos un delantero y como máximo 5 en cualquier línea de campo).

Los 4 jugadores no titulares quedan en la banca. **El MVP no hace sustituciones automáticas de banca** — ver sección 7.

Si un usuario no marca una alineación explícita para una jornada, se **hereda automáticamente** la última alineación que sí marcó (igual que FPL: no tocar el equipo no es una omisión, es "dejarlo como estaba"). Solo la primerísima jornada en la que un equipo participa exige una alineación explícita.

### 3.1 Capitán y vice-capitán

El usuario marca un capitán y un vice-capitán entre sus 11 titulares. El puntaje del capitán en esa jornada se **duplica**. Si el capitán jugó 0 minutos ese partido, el vice-capitán se duplica en su lugar. Si ambos jugaron 0 minutos, nadie se duplica esa jornada (nadie pierde puntos por esto, simplemente no hay bono).

## 4. Puntaje de un equipo en una jornada

```
puntos_equipo(jornada) = Σ puntos(titular, jornada) para los 11 titulares
                          + puntos(capitán o vice, jornada)   [el que aplique, ver 3.1]
                          − costo_transferencias(jornada)      [ver sección 5]
```

## 5. Transferencias y ventana entre jornadas

Cada jornada tiene un estado: **abierta** o **cerrada**. Mientras está abierta, el dueño de una plantilla puede:
- Cambiar su alineación titular (quién juega, quién va de banca, capitán/vice).
- Hacer **transferencias**: vender un jugador de la plantilla de 15 y comprar otro, respetando presupuesto, límite de 3 por equipo real, y la composición fija 2/5/5/3.

Cuando el operador cierra una jornada (`lock_jornada`, ver sección 8 sobre lo que queda fuera del MVP en cuanto a automatizar esto), la alineación y plantilla quedan congeladas para el cálculo de puntos de esa jornada, y se abre automáticamente la jornada siguiente.

**Abrir y cerrar jornadas es una acción manual del operador**, con su propia pantalla en la interfaz (`/admin`, Fase 4) — cualquier usuario logueado puede usarla, no hay un rol de administrador separado (es un juego entre amigos, se maneja por confianza). Para que se pueda abrir una jornada *antes* de que se juegue (que es todo el punto de un fantasy — elegir antes de saber el resultado), el pipeline de la Fase 2 numera también los partidos programados (`STATUS_SCHEDULED`), no solo los ya jugados — por defecto trae hasta 21 días hacia adelante (`scripts/update_data.py --days-ahead`).

**Transferencias gratis:** 1 por jornada. Cada transferencia adicional en la misma jornada cuesta **−4 puntos**, descontados del puntaje de esa jornada (`costo_transferencias` en la fórmula de la sección 4) — igual que FPL. Las transferencias no usadas **no se acumulan** de una jornada a otra (simplificación del MVP; FPL real permite acumular hasta 5 en temporadas recientes).

## 6. Ligas privadas

- Cualquier usuario con al menos una plantilla puede **crear una liga**, que genera un código de invitación de 6 caracteres (letras mayúsculas y dígitos, sin caracteres ambiguos: se excluyen `0/O` y `1/I/L`).
- Cualquier otro usuario se une con ese código (`unirse_liga`).
- Sin límite de miembros para el MVP.
- Un usuario puede estar en varias ligas a la vez con la misma plantilla — la plantilla es del usuario, no de la liga; las ligas solo agrupan y comparan puntajes.

## 7. Tabla de posiciones

Por cada liga, ordenada por puntos acumulados de todas las jornadas ya cerradas (suma de `puntos_equipo(jornada)` de la sección 4), de mayor a menor. Empate se rompe por puntos de la última jornada jugada (desempate simple; nada más sofisticado para el MVP).

## 8. Fuera del MVP (y por qué)

| Función de FPL | Motivo de exclusión |
|---|---|
| Sustituciones automáticas de banca (si un titular no jugó, entra automático el primer suplente de la misma línea que sí jugó) | Lógica no trivial (reglas de orden de banca, validación de formación resultante) que no es necesaria para validar si el juego engancha. Un titular que no jugó simplemente saca 0 — el usuario aprende a no alinear dudas. |
| Chips (Wildcard, Triple Captain, Bench Boost, etc.) | Añaden complejidad de estado (cuántos quedan, cuándo se pueden usar) sin aportar a la validación del concepto base. Curiosamente el competidor ya encontrado en la Fase 0 (Copita del Barrio) sí los ofrece — queda como diferenciador a evaluar si el MVP gusta. |
| Precios dinámicos automáticos | Ver sección 2.2. |
| Deadline de transferencias atado a la hora real de kickoff del primer partido de la jornada | El MVP usa un modelo más simple: el operador abre/cierra la jornada a mano (sección 5). Automatizarlo requeriría conocer de antemano las fechas de los partidos de la jornada siguiente antes de que se jueguen — posible en principio (DIMAYOR publica el fixture completo del semestre), pero no es necesario para validar la idea entre amigos. |
| Transferencias acumulables entre jornadas | Ver sección 5. |
