"""Asignación de fase del plan a partir del número de semana.

Ver CLAUDE.md / SPEC.md: plan de maratón en 30 semanas (caso de uso concreto).
Semanas: CALIBRATION 1-4, BASE 5-16, SPECIFIC 17-26, PEAK 27-28, TAPER 29-30.
"""

import math
from datetime import date

from quirun.models import Phase
from quirun.rules.constants import TOTAL_PLAN_WEEKS


def compute_week_number(
    race_date: date,
    week_start: date,
    total_weeks: int = TOTAL_PLAN_WEEKS,
) -> int:
    """Número de semana del plan (1..total_weeks) contando hacia atrás desde la carrera."""
    dias_restantes = (race_date - week_start).days
    semanas_restantes = math.ceil(dias_restantes / 7) if dias_restantes > 0 else 0
    numero = total_weeks - semanas_restantes
    return max(1, min(total_weeks, numero))


def assign_phase(week_number: int) -> Phase:
    if week_number <= 4:
        return Phase.CALIBRATION
    if week_number <= 16:
        return Phase.BASE
    if week_number <= 26:
        return Phase.SPECIFIC
    if week_number <= 28:
        return Phase.PEAK
    return Phase.TAPER
