"""Construcción de la semana de entrenamiento. Ver SPEC.md sección 7 y CLAUDE.md P1.

`generar_semana()` no recibe ni lee ningún plan previo: cada semana se
construye desde el historial real. Esto garantiza HR-2 por construcción.

Versión Hito 1: plan conservador (rodajes fáciles + una tirada larga).
En semanas 2-4 de calibración se añade una sesión corta y más rápida
(SPEC.md sección 7) para que el estimador de Critical Speed tenga datos
a distinto ritmo, no solo distinta duración al mismo ritmo fácil.
La progresión de fase e intensidad (R-ADAPT-*) llega en el Hito 2.
"""

from dataclasses import replace
from datetime import date, timedelta

from quirun.fitness.critical_speed import estimate_critical_speed
from quirun.models import (
    Activity,
    AppliedRule,
    Goal,
    Phase,
    PlannedSession,
    PlannedWeek,
    Profile,
    SessionType,
    Zone,
)
from quirun.planner.validator import Context, validar
from quirun.rules.constants import (
    CALIBRATION_VARIETY_KM,
    HR1_FALLBACK_CAP_KM,
    MAX_LONG_RUN_KM,
    MAX_RUNNING_DAYS,
)
from quirun.rules.hard import check_hr1_session_cap, check_hr3_intensity_distribution, hr1_cap_km
from quirun.rules.phases import assign_phase, compute_week_number

_DEFAULT_EASY_KM = 5.0


def _rodajes_en_ventana(historial: list[Activity], today: date) -> list[Activity]:
    ventana = today - timedelta(days=30)
    return [
        a
        for a in historial
        if ventana <= a.date <= today and a.session_type == SessionType.EASY
    ]


def _distancia_larga_base(historial: list[Activity], today: date) -> float:
    ventana = today - timedelta(days=30)
    en_ventana = [a for a in historial if ventana <= a.date <= today]
    if en_ventana:
        return max(a.distance_km for a in en_ventana)
    return HR1_FALLBACK_CAP_KM


def _distancia_facil_base(historial: list[Activity], today: date) -> float:
    rodajes = _rodajes_en_ventana(historial, today)
    if rodajes:
        return sum(a.distance_km for a in rodajes) / len(rodajes)
    return _DEFAULT_EASY_KM


def _elegir_dias(profile: Profile) -> list[int]:
    disponibles = sorted(profile.available_days)
    n_dias = max(1, min(profile.max_days_per_week, MAX_RUNNING_DAYS, len(disponibles)))
    paso = len(disponibles) / n_dias
    elegidos = sorted({disponibles[int(i * paso)] for i in range(n_dias)})
    return elegidos


def generar_semana(
    historial: list[Activity],
    goal: Goal,
    profile: Profile,
    week_start: date,
) -> PlannedWeek:
    """Genera la semana desde el historial real. No recibe ningún plan previo (HR-2)."""
    fitness = estimate_critical_speed(historial, today=week_start)
    week_number = compute_week_number(goal.race_date, week_start)
    phase = assign_phase(week_number)

    dias = _elegir_dias(profile)
    dia_tirada_larga = dias[-1]
    dias_faciles = dias[:-1]

    cap_km, _ = hr1_cap_km(historial, week_start)

    distancia_larga = round(
        min(_distancia_larga_base(historial, week_start), MAX_LONG_RUN_KM, cap_km), 1
    )
    distancia_facil = round(min(_distancia_facil_base(historial, week_start), cap_km), 1)

    incluir_calibracion = (
        phase == Phase.CALIBRATION and week_number in CALIBRATION_VARIETY_KM and dias_faciles
    )
    distancia_calibracion = round(min(CALIBRATION_VARIETY_KM.get(week_number, 0.0), cap_km), 1)

    sesiones: list[PlannedSession] = []
    for idx, dia in enumerate(dias_faciles):
        if incluir_calibracion and idx == 0:
            sesiones.append(
                PlannedSession(
                    day=dia,
                    session_type=SessionType.QUALITY,
                    distance_km=distancia_calibracion,
                    duration_min=None,
                    zone=Zone.THRESHOLD,
                    description=(
                        f"{distancia_calibracion:.1f} km a ritmo controlado, "
                        "notablemente más rápido que tus rodajes (no al máximo)"
                    ),
                    purpose="Dato de ritmo distinto para estimar tu forma real (Critical Speed)",
                )
            )
            continue
        sesiones.append(
            PlannedSession(
                day=dia,
                session_type=SessionType.EASY,
                distance_km=distancia_facil,
                duration_min=None,
                zone=Zone.EASY,
                description=f"{distancia_facil:.1f} km fácil",
                purpose="Base aeróbica, sin intensidad",
            )
        )
    sesiones.append(
        PlannedSession(
            day=dia_tirada_larga,
            session_type=SessionType.LONG,
            distance_km=distancia_larga,
            duration_min=None,
            zone=Zone.EASY,
            description=f"{distancia_larga:.1f} km tirada larga",
            purpose="Construir resistencia de base",
        )
    )
    sesiones.sort(key=lambda s: s.day)

    total_km = round(sum(s.distance_km or 0.0 for s in sesiones), 1)

    warnings: list[str] = []
    if fitness.method == "fallback_easy_pace":
        warnings.append(
            "Calibrando: aún no hay datos suficientes para estimar tu forma real."
        )

    semana_sin_trazabilidad = PlannedWeek(
        week_start=week_start,
        week_number=week_number,
        phase=phase,
        sessions=tuple(sesiones),
        total_km=total_km,
        applied_rules=(),
        fitness_used=fitness,
        warnings=tuple(warnings),
    )

    applied_rules: list[AppliedRule] = [
        check_hr1_session_cap(s, historial, week_start) for s in sesiones
    ]
    applied_rules.append(check_hr3_intensity_distribution(semana_sin_trazabilidad))

    semana = replace(semana_sin_trazabilidad, applied_rules=tuple(applied_rules))

    ctx = Context(activities=historial, today=week_start)
    return validar(semana, ctx)
