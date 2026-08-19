# QuiRun — Especificación técnica

Documento de implementación. Léelo junto a `CLAUDE.md`.

---

## 1. Modelo de datos

```python
# quirun/models.py

from dataclasses import dataclass
from datetime import date
from enum import Enum


class SessionType(Enum):
    EASY = "easy"           # rodaje fácil
    LONG = "long"           # tirada larga
    QUALITY = "quality"     # umbral o rápido
    STRENGTH = "strength"   # fuerza
    REST = "rest"


class Phase(Enum):
    CALIBRATION = "calibration"   # semanas 1-4
    BASE = "base"                 # 5-16
    SPECIFIC = "specific"         # 17-26
    PEAK = "peak"                 # 27-28
    TAPER = "taper"               # 29-30


class Zone(Enum):
    EASY = "easy"          # 70-80% CS
    MARATHON = "marathon"  # ~88% CS
    THRESHOLD = "threshold"# 92-97% CS
    FAST = "fast"          # 105-110% CS


@dataclass(frozen=True)
class Profile:
    available_days: frozenset[int]   # 0=lunes .. 6=domingo
    max_days_per_week: int = 5
    injury_notes: str = ""


@dataclass(frozen=True)
class Goal:
    race_date: date
    distance_km: float = 42.195
    target_time_s: int | None = None   # None = "terminar sano"


@dataclass(frozen=True)
class Activity:
    """Una sesión realmente ejecutada."""
    date: date
    distance_km: float
    duration_s: int
    session_type: SessionType
    rpe: int | None = None          # 1-10, señal clave del sistema
    pain_flag: bool = False
    pain_note: str = ""
    notes: str = ""

    @property
    def pace_s_per_km(self) -> float: ...
    @property
    def speed_ms(self) -> float: ...


@dataclass(frozen=True)
class FitnessEstimate:
    date: date
    cs_ms: float              # critical speed, m/s
    cs_lower_ms: float        # extremo conservador -> el que se USA
    cs_upper_ms: float
    d_prime_m: float
    n_points: int
    confidence: str           # "low" | "medium" | "high"
    method: str               # "regression" | "fallback_easy_pace"


@dataclass(frozen=True)
class PlannedSession:
    day: int                  # 0-6
    session_type: SessionType
    distance_km: float | None
    duration_min: int | None
    zone: Zone | None
    description: str          # legible: "12 km fácil" / "3x8' umbral"
    purpose: str              # por qué existe esta sesión


@dataclass(frozen=True)
class AppliedRule:
    rule_id: str              # "HR-1", "R-ADAPT-3"
    triggered: bool
    reason: str
    effect: str


@dataclass(frozen=True)
class PlannedWeek:
    week_start: date
    week_number: int          # 1..30
    phase: Phase
    sessions: tuple[PlannedSession, ...]
    total_km: float
    applied_rules: tuple[AppliedRule, ...]   # trazabilidad -> input del LLM
    fitness_used: FitnessEstimate
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class TrajectoryCheck:
    status: str               # "on_track" | "tight" | "unrealistic"
    projected_time_s: int
    projected_range_s: tuple[int, int]
    message: str
    suggested_alternative: str | None
```

---

## 2. Estructura del repositorio

```
quirun/
├── CLAUDE.md
├── README.md
├── pyproject.toml
├── docs/
│   ├── rules.md          # reglas con fuente y nivel de evidencia
│   ├── rejected.md       # qué descartamos y por qué (10% rule, ACWR)
│   └── adr/              # decisiones de arquitectura
├── quirun/
│   ├── models.py
│   ├── storage.py            # SQLite, la única capa con efectos secundarios
│   ├── fitness/
│   │   ├── critical_speed.py # estimación
│   │   └── zones.py          # CS -> ritmos por zona
│   ├── rules/
│   │   ├── constants.py      # todos los umbrales, en un solo sitio
│   │   ├── hard.py           # HR-1, HR-2, HR-3 (validadores)
│   │   ├── adapt.py          # R-ADAPT-1..8
│   │   └── phases.py         # asignación de fase, volúmenes objetivo
│   ├── planner/
│   │   ├── generator.py      # construir_semana
│   │   └── validator.py      # última barrera
│   ├── trajectory.py         # chequeo de realismo
│   └── cli.py
└── tests/
    ├── test_hard_rules.py    # PRIMERO
    ├── test_properties.py    # hypothesis
    ├── test_fitness.py
    ├── test_adapt.py
    └── fixtures/
```

---

## 3. Estimación de Critical Speed

### Modelo

Relación lineal distancia–tiempo sobre los mejores esfuerzos:

```
d = CS · t + D'
```
- `CS` (pendiente) = velocidad crítica en m/s
- `D'` (intercepto) = capacidad de trabajo por encima de CS, en metros

### Algoritmo

```python
def estimate_critical_speed(
    activities: list[Activity],
    window_weeks: int = 8,
) -> FitnessEstimate:
    """
    1. Filtrar actividades de las últimas `window_weeks`.
    2. Descartar sesiones con paradas evidentes (ritmo > 2x la mediana).
    3. Agrupar por duración en bandas: 5-12min, 12-25min, 25-45min, 45-90min.
    4. Por banda, quedarse con el punto de MAYOR velocidad media (envolvente superior).
    5. Requiere >= 3 bandas pobladas. Si no, usar fallback.
    6. Regresión lineal por mínimos cuadrados de distancia (m) sobre tiempo (s).
    7. cs_lower = CS - 1.96 * error_estandar_pendiente  <- ES EL QUE SE USA
    8. confidence segun n_points y rango de duraciones cubierto.

    Fuente: Smyth & Muniz-Pumares (2020), Med Sci Sports Exerc.
    Validado en corredores recreativos de maratón. Nivel: 🟢
    """
```

### Fallback (arranque en frío)

```python
def fallback_estimate(activities) -> FitnessEstimate:
    """
    Sin datos suficientes: asumir que el ritmo medio de rodaje ≈ 72% de CS.
    Marcar confidence="low" y method="fallback_easy_pace".
    El plan generado se etiqueta como 'calibrando'.
    Nivel: 🔴 heurística. Se sustituye en cuanto haya datos reales.
    """
```

### Zonas derivadas

Todas las zonas se calculan sobre **`cs_lower_ms`**, nunca sobre `cs_ms`. Aplicación directa de P1.

| Zona | % de cs_lower |
|---|---|
| EASY | 70–80 % |
| MARATHON | 88 % |
| THRESHOLD | 92–97 % |
| FAST | 105–110 % |

---

## 4. Restricciones duras — implementación

```python
# quirun/rules/hard.py

def check_hr1_session_cap(
    session: PlannedSession,
    activities: list[Activity],
    today: date,
) -> AppliedRule:
    """
    HR-1: ninguna sesión supera el 110% de la más larga de los últimos 30 días.

    Caso especial: si no hay actividades en la ventana (usuario nuevo o vuelta
    tras parón largo), el techo es una distancia base conservadora (8 km).
    Esto hace que el protocolo de reentrada (R-ADAPT-3) se autoproteja.

    Fuente: Frandsen et al. (2025), BJSM, n=5205. Nivel: 🟢
    """


def check_hr3_intensity_distribution(week: PlannedWeek) -> AppliedRule:
    """
    HR-3: >=75% del volumen en zona EASY, <=2 sesiones QUALITY,
    >=48h entre sesiones de calidad.
    """
```

### Validador — última barrera

```python
# quirum/planner/validator.py

def validar(week: PlannedWeek, ctx: Context) -> PlannedWeek:
    """
    Aplica TODAS las restricciones duras. Si una falla:
      1. Intentar corregir automáticamente (recortar la sesión al límite).
      2. Registrar la corrección en applied_rules.
      3. Si no es corregible, lanzar HardConstraintViolation.

    NINGUNA función pública devuelve un PlannedWeek sin pasar por aquí.
    """
```

---

## 5. Reglas de adaptación

Cada una implementada en `quirun/rules/adapt.py` como función pura que recibe estado y devuelve `AppliedRule` + ajuste.

| ID | Disparador | Efecto |
|---|---|---|
| **R-ADAPT-1** | Sesiones perdidas | Nada que recuperar. Garantizado por construcción |
| **R-ADAPT-2** | Fin de bloque de 4 semanas | Recalibrar CS. Cambio de ritmos limitado a ±3 %. Si CS baja → aplicar inmediato; si sube → amortiguado |
| **R-ADAPT-3** | Días sin correr: 7–13 / 14–27 / 28+ | Volumen al 75 % / 60 % / recalibración completa. Reconstrucción en 2 / 3 / N semanas |
| **R-ADAPT-4** | ≥3 señales de fatiga en 2 semanas | Descarga inmediata al 60 %, aunque no toque |
| **R-ADAPT-5** | CS mejora por encima de lo previsto | Actualizar ritmos, **NO** acelerar volumen |
| **R-ADAPT-6** | Sin mejora en 6–8 sem con buena adherencia | Diagnóstico en orden: recuperación → volumen fácil → ¿rodajes demasiado rápidos? Nunca añadir intensidad primero |
| **R-ADAPT-7** | Adherencia <70 % durante 3 sem por motivos de vida | Rediseñar a menos días manteniendo calidad. Tono neutro |
| **R-ADAPT-8** | Fin de bloque | Chequeo de trayectoria |

### Señales de fatiga (para R-ADAPT-4)

Cuenta como señal:
- RPE ≥ 7 en una sesión marcada como EASY
- Ritmo medio de rodaje degradado > 5 % respecto a la media de 4 semanas
- Sesión saltada con motivo "cansancio"

---

## 6. Chequeo de trayectoria (R-PER-3 / R-ADAPT-8)

Esta es la función que decide si el objetivo es realista. **El usuario no fija el objetivo de tiempo a ciegas: QuiRun lo evalúa.**

```python
def check_trajectory(
    fitness: FitnessEstimate,
    goal: Goal,
    weeks_remaining: int,
    adherence: float,
) -> TrajectoryCheck:
    """
    1. Ritmo de maratón alcanzable ≈ 88% de cs_lower.
       (Ratio conservador. Recalibrar con datos reales de tirada larga
       cuando existan: si el usuario sostiene tramos largos por encima
       del 88%, subir el ratio para ese usuario.)

    2. Mejora esperada de CS en las semanas restantes, con adherencia buena:
         conservador: 0.15% / semana
         optimista:   0.30% / semana
       Para el veredicto se usa SIEMPRE el conservador (P1).

    3. Comparar tiempo proyectado con objetivo:
         dentro del rango conservador        -> "on_track"
         solo alcanzable con el optimista    -> "tight"
         fuera de ambos                      -> "unrealistic"

    4. Si "unrealistic": proponer alternativa CONCRETA
       (tiempo objetivo revisado, o cambio de fecha).
       Se comunica pronto, no en la semana 28.

    Devolver SIEMPRE rangos, nunca un número exacto. P7 y honestidad.
    """
```

---

## 7. Fase de calibración (semanas 1–4)

Diseño importante: **el sistema no pregunta al usuario dónde está, lo averigua.**

- Semana 1: mantener lo que el usuario ya hace. Solo registrar.
- Semanas 2–4: introducir variedad de duraciones para poblar las bandas del estimador de CS (una sesión más corta y rápida, una más larga), siempre dentro de HR-1.
- Fin de semana 4: primera estimación de CS con `confidence` real + primer `TrajectoryCheck` + propuesta de objetivo.

Salida al usuario al final de la calibración: *"Con lo que he visto en 4 semanas, tu ritmo de maratón está en torno a X:XX–Y:YY. El objetivo de 3h30 es [alcanzable / ajustado / no realista en 26 semanas]."*

---

## 8. CLI

```bash
quirun init                     # perfil: días disponibles, restricciones
quirun goal set --date 2027-03-15 --distance marathon
quirun log                      # registrar sesión (interactivo)
quirun log --km 12 --time 68:00 --rpe 4
quirun week                     # ver semana actual
quirun week --next              # generar la siguiente
quirun status                   # forma, fase, adherencia, trayectoria
quirun why                      # por qué la semana es así (lee applied_rules)
quirun skip --day thu --reason work
quirun fatigue --level high
quirun pain --zone achilles --days 3
```

`quirun why` funciona **sin LLM** en la fase 1: imprime `applied_rules` en formato legible. La capa LLM luego lo hará conversacional, pero la trazabilidad ya existe desde el día uno.

---

## 9. Tests — escribir ANTES de implementar

### `tests/test_hard_rules.py`
- HR-1: sesión al 111 % del máximo de 30 días → rechazada o recortada
- HR-1: sin actividades en la ventana → techo de 8 km
- HR-1: actividad de hace 31 días **no** cuenta para la ventana
- HR-2: sesiones perdidas no aparecen en semanas posteriores
- HR-3: volumen fácil < 75 % → rechazado
- HR-3: 3 sesiones de calidad → rechazado
- HR-3: dos calidades con < 48 h entre ellas → rechazado
- Límites: >70 km, >5 días, tirada >32 km → rechazados

### `tests/test_properties.py` (hypothesis)
```python
@given(historial=historiales_arbitrarios())
def test_hr1_nunca_se_viola(historial):
    """Para CUALQUIER historial, la semana generada respeta HR-1."""
    semana = generar_semana(historial, objetivo, perfil)
    max_30d = sesion_mas_larga_ultimos_30_dias(historial)
    assert all(s.distance_km <= max_30d * 1.10 for s in semana.sessions if s.distance_km)

@given(historial=historiales_arbitrarios())
def test_invariantes_semanales(historial):
    semana = generar_semana(historial, objetivo, perfil)
    assert semana.total_km <= 70
    assert dias_de_carrera(semana) <= 5
    assert volumen_facil(semana) / semana.total_km >= 0.75
```

### `tests/test_adapt.py`
Escenarios end-to-end sobre historiales sintéticos:
- 30 semanas limpias → progresión sensata, sin violaciones
- Parón de 3 semanas en la semana 12 → reentrada correcta al 60 %
- Fatiga sostenida semanas 8–10 → descarga disparada
- Adherencia del 50 % durante 3 semanas → plan reducido a menos días
- Usuario que mejora rápido → ritmos suben, volumen no

---

## 10. Orden de implementación

### Hito 1 — Usable (objetivo: 1–2 semanas de trabajo)
1. `models.py` + `storage.py` + esquema SQLite
2. `tests/test_hard_rules.py` (fallando)
3. `rules/hard.py` + `planner/validator.py` → tests en verde
4. `fitness/critical_speed.py` con fallback
5. `rules/phases.py` + `planner/generator.py`
6. CLI: `init`, `goal set`, `log`, `week`, `why`
7. **Empezar a usarlo de verdad**

### Hito 2 — Adaptación real
8. `rules/adapt.py`: R-ADAPT-2, 3, 4
9. `trajectory.py` + fase de calibración completa
10. CLI: `status`, `skip`, `fatigue`, `pain`
11. `tests/test_properties.py`

### Hito 3 — Horizonte largo
12. R-ADAPT-5, 6, 7, 8
13. Dashboard (`rich` o HTML local)
14. `docs/rules.md` y `docs/rejected.md` completos

### Hito 4 — Capa LLM
15. Herramientas expuestas al modelo
16. Suite de evaluación adversarial contra HR-1 y HR-2
17. Explicación conversacional sobre `applied_rules`

---

## 11. Primer prompt sugerido para Claude Code

> Lee `CLAUDE.md` y `docs/SPEC.md` completos.
>
> Vamos con el Hito 1. Empieza creando `quirun/models.py` con los dataclasses de la especificación y `tests/test_hard_rules.py` con los casos listados en la sección 9 — los tests deben fallar de momento, no implementes las reglas todavía.
>
> Cuando los tests estén escritos, para y enséñamelos antes de continuar.
