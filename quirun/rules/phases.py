"""Asignación de fase del plan a partir del número de semana.

Ver CLAUDE.md / SPEC.md: plan de maratón en 30 semanas (caso de uso concreto).
Semanas: CALIBRATION 1-4, BASE 5-16, SPECIFIC 17-26, PEAK 27-28, TAPER 29-30.
"""

from datetime import date, timedelta

from quirun.models import Phase
from quirun.rules.constants import TOTAL_PLAN_WEEKS


def compute_week_number(
    race_date: date,
    week_start: date,
    total_weeks: int = TOTAL_PLAN_WEEKS,
) -> int:
    """Número de semana del plan (1..total_weeks) contando hacia atrás desde la carrera.

    `week_start` siempre es un lunes; se compara contra el lunes de la semana
    de la carrera, así la diferencia en días es siempre múltiplo exacto de 7
    y no hay que redondear (un `ceil` sobre días sueltos duplica semanas
    cuando la diferencia cae justo en un múltiplo de 7).
    """
    lunes_carrera = race_date - timedelta(days=race_date.weekday())
    semanas_antes_de_la_carrera = (lunes_carrera - week_start).days // 7
    numero = total_weeks - semanas_antes_de_la_carrera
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
