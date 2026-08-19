# CLAUDE.md — QuiRun

Lee este fichero completo al inicio de cada sesión. Contiene restricciones que no son negociables.

## Qué es QuiRun

Entrenador de running por CLI, de uso personal, para corredores **amateur**. Genera planes de entrenamiento semanales a partir de reglas explícitas con base científica, y los adapta a lo que realmente ocurre durante el entrenamiento.

Caso de uso concreto: preparación de un maratón en 30 semanas, objetivo ~5:00 min/km (3h30), **prioridad absoluta en llegar sano**.

## Arquitectura en una frase

**El motor determinista decide. El LLM interpreta y explica. Nunca al revés.**

El LLM (fase posterior) traduce lenguaje natural en llamadas a herramientas del motor y explica las decisiones. No genera sesiones de entrenamiento, no calcula cargas, no puede saltarse ninguna restricción dura.

---

## Principios de diseño (P1–P7)

Estos principios ganan a cualquier otra consideración, incluida la elegancia técnica.

**P1 — Ante la duda, prescribir menos.** Con incertidumbre (pocos datos, fatiga reportada, semana atípica), el sistema tira siempre hacia abajo. El coste de entrenar un 10 % menos es despreciable; el de una lesión son 6 semanas perdidas.

**P2 — Consistencia sobre optimización.** Optimizamos adherencia, no estímulo teórico máximo.

**P3 — El sistema debe poder decir que no.** Si un objetivo no es alcanzable con seguridad, se dice claramente. No se generan planes de fantasía.

**P4 — La vida va primero.** Saltarse un entrenamiento es normal, no un fallo. Nada de rachas, nada de lenguaje culpabilizador, nada de penalizaciones.

**P5 — No optimizar lo que no toca.** Sin seguimiento de peso, sin recomendaciones dietéticas, sin composición corporal. Métricas del sistema: km, ritmos, sensación. Punto.

**P6 — Ante dolor, parar y derivar.** El sistema no diagnostica. Ante dolor persistente recorta carga y recomienda un profesional.

**P7 — Simplicidad sobre sofisticación.** Si una regla añade complejidad y su efecto es <2 % de rendimiento, no se implementa.

---

## Restricciones duras (inviolables)

Estas tres se validan en código y tienen tests dedicados. **Ninguna ruta del programa puede devolver un plan que las incumpla.**

### HR-1 — Techo de sesión individual
Ninguna sesión planificada supera el **110 % de la sesión más larga de los últimos 30 días** registrada.
*Fuente: Frandsen et al. (2025), BJSM, cohorte de 5.205 corredores. Mejor predictor conocido de lesión por sobreuso en corredores recreativos.*

### HR-2 — Re-anclaje, nunca recuperación
Las sesiones perdidas **no se recuperan jamás**. No se acumulan, no se redistribuyen a semanas posteriores. Cada semana se genera desde el historial real.
*Garantizado por construcción: `generar_semana()` no recibe ni lee ningún plan previo.*

### HR-3 — Distribución de intensidad
Mínimo **75 % del volumen semanal en zona fácil**. Máximo **2 sesiones de calidad por semana**, separadas por ≥48 h.

### Límites adicionales
- Volumen semanal ≤ 70 km
- Días de carrera ≤ 5/semana, mínimo 2 días de descanso completo
- Tirada larga ≤ 32 km

---

## Cómo trabajar en este repo

1. **Tests antes que implementación** para todo lo que toque reglas. Las restricciones duras se testean primero.
2. **Las reglas son funciones puras.** Sin efectos secundarios, sin acceso a BD dentro de la lógica de reglas. Entrada → salida.
3. **Toda regla lleva su fuente.** Docstring con referencia bibliográfica y nivel de evidencia (🟢 sólida / 🟡 razonable / 🔴 heurística).
4. **Trazabilidad obligatoria.** Cada semana generada registra qué reglas se evaluaron, cuáles se aplicaron y por qué. Este registro es lo que el LLM leerá después.
5. **`validar()` es la última barrera.** Toda semana pasa por ahí antes de devolverse. Si falla, se corrige o se lanza excepción — nunca se devuelve sin validar.

## Stack

- Python 3.11+
- SQLite (stdlib `sqlite3` o SQLModel)
- `typer` para CLI, `rich` para salida
- `pytest` + `hypothesis` para property-based testing de las reglas duras
- Sin dependencias de ML. No se necesitan y violarían P7.

## Convenciones

- Español en la interfaz de usuario, inglés en el código y nombres de variables
- Distancias en km, ritmos en min/km, velocidades internas en m/s
- Fechas siempre ISO, semanas empiezan en lunes
- Type hints en todo. `mypy` limpio.

## Qué NO construir

Lista explícita para evitar scope creep:
- ❌ Seguimiento de peso o composición corporal
- ❌ Rachas, badges, gamificación, notificaciones de presión
- ❌ ACWR o métricas de riesgo cuestionadas
- ❌ Modelos de ML / predicción de lesiones (n=1, sin datos etiquetados)
- ❌ Trabajo de velocidad pura (zona R de Daniels): no aporta a este perfil
- ❌ Predicciones de marca con falsa precisión: siempre rangos
- ❌ Integración con Strava (fase muy posterior, no bloquea nada)

## Tono del sistema hacia el usuario

Como un entrenador con experiencia hablando con un amigo. Honesto sobre la incertidumbre, sin hype, y **cómodo diciendo "descansa"**. Si el usuario reporta fatiga tres semanas seguidas, la respuesta correcta no es optimizar el plan: es preguntar cómo duerme.
