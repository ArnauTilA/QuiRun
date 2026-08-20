"""Restricciones duras: HR-1 (techo de sesión) y HR-3 (distribución de intensidad).

Ver CLAUDE.md, sección "Restricciones duras (inviolables)", y SPEC.md sección 4.
Estas funciones son puras: entrada -> AppliedRule, sin efectos secundarios.
"""

from datetime import date, timedelta

from quirun.models import Activity, AppliedRule, PlannedSession, PlannedWeek, SessionType, Zone
from quirun.rules.constants import (
    HR1_CAP_RATIO,
    HR1_FALLBACK_CAP_KM,
    HR1_WINDOW_DAYS,
    HR3_MAX_QUALITY_SESSIONS,
    HR3_MIN_EASY_RATIO,
    HR3_MIN_HOURS_BETWEEN_QUALITY,
)


def hr1_cap_km(activities: list[Activity], today: date) -> tuple[float, str]:
    """
    Techo HR-1 en km y descripción legible de su origen.

    Caso especial: si no hay actividades en los últimos 30 días (usuario nuevo
    o vuelta tras parón largo), el techo se calcula sobre una distancia base
    conservadora (8 km). Esto hace que el protocolo de reentrada (R-ADAPT-3)
    se autoproteja.
    """
    window_start = today - timedelta(days=HR1_WINDOW_DAYS)
    en_ventana = [a for a in activities if window_start <= a.date <= today]

    if en_ventana:
        max_dist = max(a.distance_km for a in en_ventana)
        base_desc = f"{max_dist:.1f} km (máximo real de los últimos 30 días)"
    else:
        max_dist = HR1_FALLBACK_CAP_KM
        base_desc = f"{HR1_FALLBACK_CAP_KM:.1f} km (sin actividades en los últimos 30 días, techo base)"

    return max_dist * HR1_CAP_RATIO, base_desc


def check_hr1_session_cap(
    session: PlannedSession,
    activities: list[Activity],
    today: date,
) -> AppliedRule:
    """
    HR-1: ninguna sesión supera el 110% de la más larga de los últimos 30 días.

    Fuente: Frandsen et al. (2025), BJSM, n=5205. Nivel: 🟢
    """
    cap, base_desc = hr1_cap_km(activities, today)
    distancia = session.distance_km or 0.0
    triggered = distancia > cap

    if triggered:
        reason = f"Sesión de {distancia:.1f} km supera el techo de {cap:.1f} km (110% de {base_desc})"
        effect = f"Recortar la sesión a {cap:.1f} km"
    else:
        reason = f"Sesión de {distancia:.1f} km respeta el techo de {cap:.1f} km (110% de {base_desc})"
        effect = "Ninguno"

    return AppliedRule(rule_id="HR-1", triggered=triggered, reason=reason, effect=effect)


def check_hr3_intensity_distribution(week: PlannedWeek) -> AppliedRule:
    """
    HR-3: >=75% del volumen en zona EASY, <=2 sesiones QUALITY,
    >=48h entre sesiones de calidad.
    """
    total_km = week.total_km
    easy_km = sum(s.distance_km or 0.0 for s in week.sessions if s.zone == Zone.EASY)
    quality_sessions = sorted(
        (s for s in week.sessions if s.session_type == SessionType.QUALITY),
        key=lambda s: s.day,
    )

    problems: list[str] = []

    if total_km > 0:
        easy_ratio = easy_km / total_km
        if easy_ratio < HR3_MIN_EASY_RATIO:
            problems.append(
                f"volumen fácil {easy_ratio:.0%} por debajo del mínimo {HR3_MIN_EASY_RATIO:.0%}"
            )

    if len(quality_sessions) > HR3_MAX_QUALITY_SESSIONS:
        problems.append(
            f"{len(quality_sessions)} sesiones de calidad, máximo {HR3_MAX_QUALITY_SESSIONS}"
        )

    for previa, siguiente in zip(quality_sessions, quality_sessions[1:]):
        gap_h = (siguiente.day - previa.day) * 24
        if gap_h < HR3_MIN_HOURS_BETWEEN_QUALITY:
            problems.append(
                f"sesiones de calidad separadas por {gap_h}h, mínimo {HR3_MIN_HOURS_BETWEEN_QUALITY}h"
            )

    triggered = bool(problems)
    reason = "; ".join(problems) if problems else "distribución de intensidad correcta"
    effect = "Recortar o redistribuir sesiones de calidad" if triggered else "Ninguno"

    return AppliedRule(rule_id="HR-3", triggered=triggered, reason=reason, effect=effect)
