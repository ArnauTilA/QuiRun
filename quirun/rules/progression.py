"""Progresión de la tirada larga.

Sustituye a cualquier tabla fija "semana N -> X km": siempre parte de la
tirada larga real más reciente (P1, HR-2) y la hace crecer de forma
gradual, acotada por HR-1 (el mismo techo de seguridad de sesión
individual, no una cifra nueva), con descargas periódicas.
"""

import math
from datetime import date, timedelta

from quirun.models import Activity, Phase, SessionType
from quirun.rules.constants import (
    CUTBACK_EVERY_N_WEEKS,
    CUTBACK_REDUCTION_RATIO,
    HR1_FALLBACK_CAP_KM,
    LONG_RUN_GROWTH_RATIO,
    TARGET_LONG_RUN_KM,
)


def redondear_bajo(valor: float, decimales: int = 1) -> float:
    """Redondea siempre hacia abajo.

    Con round() normal, recortar una distancia a un techo (p.ej. cap_km de
    HR-1, que rara vez cae en una cifra "redonda") y luego redondear a 1
    decimal puede empujarla POR ENCIMA del techo real sin redondear
    (8.8 * 1.10 = 9.68 -> round() da 9.7, que ya viola el 9.68 exacto que
    comprueba el validador). Redondear hacia abajo no tiene ese problema.
    """
    factor: int = 10**decimales
    return float(math.floor(valor * factor) / factor)


def current_long_run_km(activities: list[Activity], today: date, window_days: int = 30) -> float:
    """Tirada larga más larga de los últimos `window_days` días. Fallback si no hay ninguna."""
    ventana = today - timedelta(days=window_days)
    en_ventana = [
        a for a in activities if ventana <= a.date <= today and a.session_type == SessionType.LONG
    ]
    if en_ventana:
        return max(a.distance_km for a in en_ventana)
    return HR1_FALLBACK_CAP_KM


def is_cutback_week(week_number: int) -> bool:
    return week_number % CUTBACK_EVERY_N_WEEKS == 0


def next_long_run_km(
    current_km: float,
    week_number: int,
    phase: Phase,
    cap_km: float,
    target_km: float = TARGET_LONG_RUN_KM,
) -> float:
    """Siguiente tirada larga a prescribir.

    Semana 1: mantener lo que el usuario ya hace, solo observar (SPEC.md
    sección 7). Taper y semanas de descarga: reducir, reutilizando el
    mismo ratio de descarga en ambos casos. Resto: subir hacia el
    objetivo al ritmo máximo que HR-1 permitiría para cualquier sesión,
    sin superar nunca el techo de seguridad real (`cap_km`).
    """
    if week_number <= 1:
        return redondear_bajo(current_km)

    if phase == Phase.TAPER or (is_cutback_week(week_number) and current_km > HR1_FALLBACK_CAP_KM):
        return redondear_bajo(current_km * CUTBACK_REDUCTION_RATIO)

    if current_km >= target_km:
        return redondear_bajo(current_km)

    subida = current_km * LONG_RUN_GROWTH_RATIO
    return redondear_bajo(min(subida, target_km, cap_km))
