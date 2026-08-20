"""Ritmos reales recientes. Sin Critical Speed, sin regresión, sin modelo.

Se descartó el enfoque de Critical Speed (regresión sobre bandas de
duración): exigía prescribir sesiones más rápidas solo para alimentar el
modelo, y se degradaba sola a las pocas semanas sin recalibración
continua (ver historial de decisión en el repo). Esta versión usa
directamente lo que el usuario ha corrido: más honesto con menos datos,
y no puede desviarse por un mal ajuste estadístico.
"""

import statistics
from datetime import date, timedelta

from quirun.models import Activity, PaceEstimate, SessionType

_VENTANA_DIAS = 56  # 8 semanas


def estimate_pace(activities: list[Activity], today: date) -> PaceEstimate:
    ventana = today - timedelta(days=_VENTANA_DIAS)
    recientes = [a for a in activities if ventana <= a.date <= today and a.distance_km > 0]

    rodajes = [a for a in recientes if a.session_type == SessionType.EASY]
    tiradas_largas = [a for a in recientes if a.session_type == SessionType.LONG]

    easy_pace = statistics.fmean(a.pace_s_per_km for a in rodajes) if rodajes else None
    long_pace = statistics.fmean(a.pace_s_per_km for a in tiradas_largas) if tiradas_largas else None

    return PaceEstimate(
        date=today,
        easy_pace_s_km=easy_pace,
        long_pace_s_km=long_pace,
        n_easy=len(rodajes),
        n_long=len(tiradas_largas),
    )
