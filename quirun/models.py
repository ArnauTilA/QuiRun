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
    EASY = "easy"            # 70-80% CS
    MARATHON = "marathon"    # ~88% CS
    THRESHOLD = "threshold"  # 92-97% CS
    FAST = "fast"            # 105-110% CS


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
class FitnessEstimate:
    date: date
    cs_ms: float               # critical speed, m/s
    cs_lower_ms: float         # extremo conservador -> el que se USA
    cs_upper_ms: float
    d_prime_m: float
    n_points: int
    confidence: str            # "low" | "medium" | "high"
    method: str                # "regression" | "fallback_easy_pace"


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
    fitness_used: FitnessEstimate
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class TrajectoryCheck:
    status: str                 # "on_track" | "tight" | "unrealistic"
    projected_time_s: int
    projected_range_s: tuple[int, int]
    message: str
    suggested_alternative: str | None
