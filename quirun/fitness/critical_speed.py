"""Estimación de Critical Speed (CS) a partir del historial real.

Ver SPEC.md sección 3. Regla pura: entrada -> FitnessEstimate.
Todas las zonas se calculan después sobre `cs_lower_ms`, nunca sobre `cs_ms` (P1).
"""

import math
import statistics
from datetime import date, timedelta

from quirun.models import Activity, FitnessEstimate, SessionType

# Bandas de duración (segundos): 5-12min, 12-25min, 25-45min, 45-90min
_BANDS: tuple[tuple[int, int], ...] = ((300, 720), (720, 1500), (1500, 2700), (2700, 5400))

_MIN_BANDAS_POBLADAS = 3
_DEFAULT_EASY_SPEED_MS = 1000 / 420  # ~7:00/km, arranque en frío sin ningún dato
_EASY_TO_CS_RATIO = 0.72


def fallback_estimate(activities: list[Activity], today: date) -> FitnessEstimate:
    """
    Sin datos suficientes: asumir que el ritmo medio de rodaje ≈ 72% de CS.
    Marcar confidence="low" y method="fallback_easy_pace".
    El plan generado se etiqueta como 'calibrando'.
    Nivel: 🔴 heurística. Se sustituye en cuanto haya datos reales.
    """
    rodajes = [
        a
        for a in activities
        if a.session_type == SessionType.EASY and a.distance_km > 0 and a.duration_s > 0
    ]

    if rodajes:
        velocidad_media = statistics.fmean(a.speed_ms for a in rodajes)
    else:
        velocidad_media = _DEFAULT_EASY_SPEED_MS

    cs = velocidad_media / _EASY_TO_CS_RATIO

    return FitnessEstimate(
        date=today,
        cs_ms=cs,
        cs_lower_ms=cs,
        cs_upper_ms=cs,
        d_prime_m=0.0,
        n_points=len(rodajes),
        confidence="low",
        method="fallback_easy_pace",
    )


def estimate_critical_speed(
    activities: list[Activity],
    today: date,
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
    window_start = today - timedelta(weeks=window_weeks)
    recientes = [
        a
        for a in activities
        if window_start <= a.date <= today and a.distance_km > 0 and a.duration_s > 0
    ]
    if not recientes:
        return fallback_estimate(activities, today)

    mediana_ritmo = statistics.median(a.pace_s_per_km for a in recientes)
    validas = [a for a in recientes if a.pace_s_per_km <= mediana_ritmo * 2]

    puntos: list[Activity] = []
    for banda_min, banda_max in _BANDS:
        candidatas = [a for a in validas if banda_min <= a.duration_s <= banda_max]
        if candidatas:
            puntos.append(max(candidatas, key=lambda a: a.speed_ms))

    if len(puntos) < _MIN_BANDAS_POBLADAS:
        return fallback_estimate(activities, today)

    xs = [float(a.duration_s) for a in puntos]
    ys = [a.distance_km * 1000 for a in puntos]
    n = len(puntos)

    x_media = statistics.fmean(xs)
    y_media = statistics.fmean(ys)
    sxx = sum((x - x_media) ** 2 for x in xs)

    if sxx == 0:
        return fallback_estimate(activities, today)

    sxy = sum((x - x_media) * (y - y_media) for x, y in zip(xs, ys))
    cs = sxy / sxx
    d_prime = y_media - cs * x_media

    if n > 2:
        residuos = [y - (cs * x + d_prime) for x, y in zip(xs, ys)]
        varianza_residual = sum(r**2 for r in residuos) / (n - 2)
        error_estandar = math.sqrt(varianza_residual / sxx)
    else:
        # sin grados de libertad para estimar el error: penalización conservadora (P1)
        error_estandar = cs * 0.15

    cs_lower = max(cs - 1.96 * error_estandar, cs * 0.5)
    cs_upper = cs + 1.96 * error_estandar

    rango_duraciones = max(xs) - min(xs)
    if n >= 4 and rango_duraciones >= 1500:
        confidence = "high"
    elif n >= 3:
        confidence = "medium"
    else:
        confidence = "low"

    return FitnessEstimate(
        date=today,
        cs_ms=cs,
        cs_lower_ms=cs_lower,
        cs_upper_ms=cs_upper,
        d_prime_m=d_prime,
        n_points=n,
        confidence=confidence,
        method="regression",
    )
