"""Modelo de datos de QuiRun.

Ver SPEC.md sección 1. Todos los dataclasses son inmutables (frozen):
el motor de reglas es puro, entrada -> salida, sin mutación de estado.
"""

from dataclasses import dataclass
from datetime import date
from enum import Enum


class SessionType(Enum):
    EASY = "easy"           # rodaje fácil
    LONG = "long"            # tirada larga
    QUALITY = "quality"      # umbral o rápido
    STRENGTH = "strength"    # fuerza
    REST = "rest"


class Phase(Enum):
    CALIBRATION = "calibration"   # semanas 1-4
    BASE = "base"                 # 5-16
    SPECIFIC = "specific"         # 17-26
    PEAK = "peak"                 # 27-28
    TAPER = "taper"               # 29-30


class Zone(Enum):
    """Clasificación de intensidad de una sesión. Ver HR-3: solo EASY cuenta
    como volumen fácil; el resto es lo que limita el 25% restante."""

    EASY = "easy"
    MARATHON = "marathon"
    THRESHOLD = "threshold"
    FAST = "fast"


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
    def pace_s_per_km(self) -> float:
        return self.duration_s / self.distance_km

    @property
    def speed_ms(self) -> float:
        return (self.distance_km * 1000) / self.duration_s


@dataclass(frozen=True)
class SkipEvent:
    """Una sesión que el usuario decide no hacer, con motivo (P4: no es un fallo).

    No se usa para "recuperar" nada (HR-2): solo alimenta señales de
    adaptación, p.ej. R-ADAPT-4 cuando el motivo es cansancio.
    """

    date: date
    reason: str


@dataclass(frozen=True)
class PaceEstimate:
    """Ritmos reales recientes. Sin modelo fisiológico: son datos, no una predicción.

    `long_pace_s_km` es el proxy que usa el sistema para "ritmo de maratón":
    el ritmo real de tus tiradas largas recientes, sin ningún ajuste ni
    conversión. Es menos preciso que un modelo ajustado, pero no puede
    equivocarse por mal ajuste de un modelo con pocos datos.
    """

    date: date
    easy_pace_s_km: float | None
    long_pace_s_km: float | None
    n_easy: int
    n_long: int


@dataclass(frozen=True)
class PlannedSession:
    day: int                   # 0-6
    session_type: SessionType
    distance_km: float | None
    duration_min: int | None
    zone: Zone | None
    description: str           # legible: "12 km fácil" / "3x8' umbral"
    purpose: str                # por qué existe esta sesión


@dataclass(frozen=True)
class AppliedRule:
    rule_id: str                # "HR-1", "R-ADAPT-3"
    triggered: bool
    reason: str
    effect: str


@dataclass(frozen=True)
class PlannedWeek:
    week_start: date
    week_number: int            # 1..30
    phase: Phase
    sessions: tuple[PlannedSession, ...]
    total_km: float
    applied_rules: tuple[AppliedRule, ...]   # trazabilidad -> input del LLM
    pace_used: PaceEstimate
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class TrajectoryCheck:
    """Viabilidad de llegar a la carrera con una base de resistencia segura.

    Basado en volumen/tirada larga, no en una predicción de ritmo o marca:
    ver CLAUDE.md P1 y "Predicciones de marca con falsa precisión".
    """

    status: str                  # "on_track" | "tight" | "unrealistic"
    current_long_run_km: float
    target_long_run_km: float
    weeks_remaining: int
    weeks_needed_min: int        # mínimo de semanas para llegar de forma segura (HR-1)
    message: str
    suggested_alternative: str | None
