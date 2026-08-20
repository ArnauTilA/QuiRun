"""Última barrera antes de devolver una semana. Ver CLAUDE.md, regla 5.

Toda semana pasa por `validar()` antes de devolverse. Si falla una
restricción dura y no es corregible aquí, se lanza HardConstraintViolation.
Ninguna función pública devuelve un PlannedWeek sin pasar por aquí.
"""

from dataclasses import dataclass
from datetime import date

from quirun.models import Activity, PlannedWeek, SessionType
from quirun.rules.constants import MAX_LONG_RUN_KM, MAX_RUNNING_DAYS, MAX_WEEKLY_KM
from quirun.rules.hard import check_hr1_session_cap, check_hr3_intensity_distribution


class HardConstraintViolation(Exception):
    """Una semana propuesta incumple una restricción dura y no se pudo corregir."""


@dataclass(frozen=True)
class Context:
    """Historial necesario para validar HR-1. Si es None, se omite ese chequeo."""

    activities: list[Activity]
    today: date


def validar(week: PlannedWeek, ctx: Context | None) -> PlannedWeek:
    """
    Aplica todas las restricciones duras. Si una falla:
      1. (De momento) no se corrige automáticamente: se lanza HardConstraintViolation.
      2. La corrección automática (recortar al límite) se añade cuando el
         generador la necesite en la práctica.

    NINGUNA función pública devuelve un PlannedWeek sin pasar por aquí.
    """
    problemas: list[str] = []

    if week.total_km > MAX_WEEKLY_KM:
        problemas.append(f"Volumen semanal {week.total_km:.1f} km supera el máximo de {MAX_WEEKLY_KM} km")

    dias_de_carrera = {
        s.day for s in week.sessions if s.session_type != SessionType.REST and s.distance_km
    }
    if len(dias_de_carrera) > MAX_RUNNING_DAYS:
        problemas.append(
            f"{len(dias_de_carrera)} días de carrera superan el máximo de {MAX_RUNNING_DAYS}"
        )

    for sesion in week.sessions:
        if (
            sesion.session_type == SessionType.LONG
            and sesion.distance_km
            and sesion.distance_km > MAX_LONG_RUN_KM
        ):
            problemas.append(
                f"Tirada larga de {sesion.distance_km:.1f} km supera el máximo de {MAX_LONG_RUN_KM} km"
            )

    hr3 = check_hr3_intensity_distribution(week)
    if hr3.triggered:
        problemas.append(f"HR-3: {hr3.reason}")

    if ctx is not None:
        for sesion in week.sessions:
            if not sesion.distance_km:
                continue
            hr1 = check_hr1_session_cap(sesion, ctx.activities, ctx.today)
            if hr1.triggered:
                problemas.append(f"HR-1 (día {sesion.day}): {hr1.reason}")

    if problemas:
        raise HardConstraintViolation("; ".join(problemas))

    return week
