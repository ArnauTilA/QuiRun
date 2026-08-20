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
class PaceEstimate:
    """Ritmos reales recientes. Sin Critical Speed (descartado, ver sección 3)."""
    date: date
    easy_pace_s_km: float | None
    long_pace_s_km: float | None   # proxy de "ritmo de maratón": dato real, sin ajuste
    n_easy: int
    n_long: int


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
    pace_used: PaceEstimate
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class TrajectoryCheck:
    """Viabilidad basada en volumen/tirada larga, no en predicción de ritmo."""
    status: str                 # "on_track" | "tight" | "unrealistic"
    current_long_run_km: float
    target_long_run_km: float
    weeks_remaining: int
    weeks_needed_min: int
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
│   │   └── pace.py           # ritmos reales recientes, sin modelo (sección 3)
│   ├── rules/
│   │   ├── constants.py      # todos los umbrales, en un solo sitio
│   │   ├── hard.py           # HR-1, HR-2, HR-3 (validadores)
│   │   ├── progression.py    # progresión de tirada larga (sección 3)
│   │   ├── adapt.py          # R-ADAPT-1..8 (pendiente, Hito 2)
│   │   └── phases.py         # asignación de fase
│   ├── planner/
│   │   ├── generator.py      # generar_semana
│   │   └── validator.py      # última barrera
│   ├── trajectory.py         # chequeo de viabilidad (sección 6)
│   ├── dashboard.py          # dashboard HTML local (Hito 3, adelantado)
│   └── cli.py
└── tests/
    ├── test_hard_rules.py    # PRIMERO
    ├── test_properties.py    # hypothesis
    ├── test_fitness.py
    ├── test_adapt.py
    └── fixtures/
```

---

## 3. Ritmo y progresión (Critical Speed descartado)

**Decisión de diseño (post-Hito 1):** se probó un estimador de Critical
Speed (regresión sobre bandas de duración, Smyth & Muniz-Pumares 2020).
Se descartó: para dar una estimación real exigía prescribir sesiones más
rápidas solo para alimentar el modelo (variedad de ritmo, no solo de
duración — sin eso la regresión mide tu ritmo fácil, no una CS real), y
la estimación se degradaba sola de vuelta al fallback a las ~8-9 semanas
sin recalibración continua. Mucha maquinaria y algo de riesgo (forzar
ritmos más rápidos pronto) para una herramienta de uso personal — choca
con P1 y P7. Ver `quirun/fitness/pace.py` y el historial de commits para
el razonamiento completo.

### Ritmo: datos reales, sin modelo

```python
def estimate_pace(activities: list[Activity], today: date) -> PaceEstimate:
    """
    Media de ritmo (seg/km) de rodajes fáciles y de tiradas largas en las
    últimas 8 semanas. Sin regresión, sin conversión, sin ajuste.
    `long_pace_s_km` es el proxy de "ritmo de maratón": el ritmo real de
    tus tiradas largas, tal cual. Menos preciso que un modelo ajustado,
    pero no se puede desviar por mal ajuste con pocos datos.
    Nivel: dato observado, no una regla con nivel de evidencia propio.
    """
```

### Progresión: tirada larga hacia un objetivo, acotada por HR-1

Sustituye a cualquier tabla fija "semana N → X km". Ver
`quirun/rules/progression.py`.

```python
def next_long_run_km(
    current_km: float,      # tirada larga real más reciente (P1, HR-2)
    week_number: int,
    phase: Phase,
    cap_km: float,           # mismo techo que usa HR-1, no una cifra nueva
    target_km: float = TARGET_LONG_RUN_KM,   # 30 km — 🟡 razonable, por debajo
                                              # de la distancia de carrera completa
) -> float:
    """
    Semana 1: mantener lo que el usuario ya hace, solo observar.
    Taper o semana de descarga (cada 4 semanas): reducir un 25%.
    Resto: subir hacia el objetivo al ritmo máximo que HR-1 permitiría
    para cualquier sesión (110%), acotado siempre por `cap_km`.

    El volumen semanal total NO tiene un objetivo propio: crece de forma
    orgánica junto con la tirada larga (para amateurs, la tirada larga
    suele rondar el 35-45% del volumen semanal). El único techo de
    volumen sigue siendo MAX_WEEKLY_KM=70.
    """
```

**Nota de implementación importante:** redondear una distancia recortada
a un techo (`cap_km`) con `round()` normal puede empujarla ligeramente
por encima del techo real sin redondear (ej. `8.8 × 1.10 = 9.68` →
`round()` da `9.7`, que ya viola el `9.68` exacto que comprueba el
validador). `redondear_bajo()` en `progression.py` redondea siempre hacia
abajo para evitarlo.

**Nota de implementación importante (2):** el rodaje fácil "base" se
calcula con el **máximo** reciente de rodajes fáciles, no la media. Con
la media, cada semana de descarga mete un valor más bajo en la ventana
de 30 días, la siguiente media ya parte más baja, y así en trinquete
hasta casi desaparecer en pocos meses. El máximo no tiene ese problema.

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
| **R-ADAPT-2** | Fin de bloque de 4 semanas | Ya cubierto por la progresión de tirada larga (`rules/progression.py`): descarga automática cada 4 semanas, sin necesidad de una regla aparte |
| **R-ADAPT-3** | Días sin correr: 7–13 / 14–27 / 28+ | Volumen al 75 % / 60 % / recalibración completa. Reconstrucción en 2 / 3 / N semanas |
| **R-ADAPT-4** | ≥3 señales de fatiga en 2 semanas | Descarga inmediata al 60 %, aunque no toque |
| **R-ADAPT-5** | *(retirada — era sobre CS, ver sección 3)* | — |
| **R-ADAPT-6** | Sin mejora en 6–8 sem con buena adherencia | Diagnóstico en orden: recuperación → volumen fácil → ¿rodajes demasiado rápidos? Nunca añadir intensidad primero |
| **R-ADAPT-7** | Adherencia <70 % durante 3 sem por motivos de vida | Rediseñar a menos días manteniendo calidad. Tono neutro |
| **R-ADAPT-8** | Fin de bloque | Chequeo de trayectoria |

### Señales de fatiga (para R-ADAPT-4)

Cuenta como señal:
- RPE ≥ 7 en una sesión marcada como EASY
- Ritmo medio de rodaje degradado > 5 % respecto a la media de 4 semanas
- Sesión saltada con motivo "cansancio"

---

## 6. Chequeo de trayectoria (rediseñado: volumen, no ritmo)

Esta es la función que decide si el objetivo es alcanzable con seguridad.
**El usuario no fija el objetivo a ciegas: QuiRun lo evalúa.** Ver
`quirun/trajectory.py`.

No predice ritmo ni marca (eso era el enfoque de Critical Speed,
descartado — ver sección 3). Responde una pregunta más simple y más
robusta: dado dónde está la tirada larga hoy y cuántas semanas quedan,
¿da tiempo a llegar a una base de resistencia segura sin forzar subidas
más agresivas de lo que HR-1 permite?

```python
def check_trajectory(
    current_long_run_km: float,
    weeks_remaining: int,
    target_long_run_km: float = TARGET_LONG_RUN_KM,   # 30 km
) -> TrajectoryCheck:
    """
    1. Pasos necesarios para llegar de la tirada actual al objetivo,
       subiendo al máximo ritmo que HR-1 permitiría cada vez (110%).
    2. Cada paso necesita una semana de asimilación/descarga detrás:
       dos semanas por paso. 🟡 razonable (periodización), no un
       estudio específico.
    3. Comparar semanas necesarias con semanas disponibles (menos el
       taper):
         con holgura (<70% de las disponibles)  -> "on_track"
         ajustado pero posible                  -> "tight"
         no llega                                -> "unrealistic"
    4. Si "unrealistic": proponer alternativa CONCRETA (más semanas
       necesarias, u objetivo de tirada larga más corto / "terminar sano").
       Se comunica pronto, no en la semana 28.

    Devolver SIEMPRE rangos/semanas, nunca una marca proyectada. P7 y honestidad.
    """
```

---

## 7. Primeras semanas (fase de calibración)

Diseño importante: **el sistema no pregunta al usuario dónde está, lo averigua** — parte siempre de la tirada larga y el rodaje real más recientes (P1, HR-2).

- Semana 1: mantener lo que el usuario ya hace. Solo registrar, no se toca nada todavía (`next_long_run_km` devuelve la tirada actual sin cambios).
- Semanas 2 en adelante: la progresión de `rules/progression.py` empieza a hacer crecer la tirada larga hacia el objetivo, con descargas cada 4 semanas.
- Con la primera tirada larga registrada, `quirun status`/`dashboard` ya muestran un `TrajectoryCheck` real: no hace falta esperar a semana 4 (ya no hay estimador que calibrar).

Salida al usuario: *"Tirada larga actual: X km. [Con margen / Justo / No da tiempo] para llegar a 30 km en las N semanas que quedan."*

---

## 8. CLI

```bash
quirun init                     # perfil: días disponibles, restricciones
quirun goal set --date 2027-03-15 --distance marathon
quirun log                      # registrar sesión (interactivo)
quirun log --km 12 --time 68:00 --rpe 4
quirun week                     # ver semana actual
quirun week --next              # generar la siguiente
quirun status                   # fase, tirada larga actual, viabilidad (TrajectoryCheck)
quirun why                      # por qué la semana es así (lee applied_rules)
quirun dashboard                # HTML local: progreso, historial, próximas semanas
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
