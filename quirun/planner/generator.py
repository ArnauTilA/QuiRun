"""Construcción de la semana de entrenamiento. Ver SPEC.md sección 7 y CLAUDE.md P1.

`generar_semana()` no recibe ni lee ningún plan previo: cada semana se
construye desde el historial real. Esto garantiza HR-2 por construcción.

La tirada larga progresa hacia TARGET_LONG_RUN_KM, acotada por HR-1 (mismo
techo de seguridad que cualquier sesión), con descargas periódicas y taper
al final. El resto de días son rodajes fáciles que reflejan tu media
reciente real, reducidos también en semanas de descarga/taper.
"""

from dataclasses import replace
from datetime import date, timedelta

from quirun.fitness.pace import estimate_pace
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
from quirun.rules.constants import CUTBACK_REDUCTION_RATIO, MAX_RUNNING_DAYS
from quirun.rules.hard import check_hr1_session_cap, check_hr3_intensity_distribution, hr1_cap_km
from quirun.rules.phases import assign_phase, compute_week_number
from quirun.rules.progression import (
    current_long_run_km,
    is_cutback_week,
    next_long_run_km,
    redondear_bajo,
)

_DEFAULT_EASY_KM = 5.0


def _rodajes_en_ventana(historial: list[Activity], today: date) -> list[Activity]:
    ventana = today - timedelta(days=30)
    return [
        a
        for a in historial
        if ventana <= a.date <= today and a.session_type == SessionType.EASY
    ]


def _distancia_facil_base(historial: list[Activity], today: date) -> float:
    """Tamaño "normal" del rodaje fácil: el máximo reciente, no la media.

    La media se ve arrastrada hacia abajo por las propias semanas de
    descarga que este mismo generador prescribe (cada descarga mete un
    valor más bajo en la ventana, la siguiente media ya parte más baja,
    y así en trinquete hasta casi desaparecer en 30 semanas). El máximo
    no tiene ese problema: una sola semana normal dentro de la ventana
    basta para que el rodaje "normal" no se erosione.
    """
    rodajes = _rodajes_en_ventana(historial, today)
    if rodajes:
        return max(a.distance_km for a in rodajes)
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
    pace = estimate_pace(historial, today=week_start)
    week_number = compute_week_number(goal.race_date, week_start)
    phase = assign_phase(week_number)

    dias = _elegir_dias(profile)
    dia_tirada_larga = dias[-1]
    dias_faciles = dias[:-1]

    cap_km, _ = hr1_cap_km(historial, week_start)

    tirada_actual = current_long_run_km(historial, week_start)
    distancia_larga = next_long_run_km(tirada_actual, week_number, phase, cap_km)

    distancia_facil = redondear_bajo(min(_distancia_facil_base(historial, week_start), cap_km))
    if week_number > 1 and (phase == Phase.TAPER or is_cutback_week(week_number)):
        distancia_facil = redondear_bajo(distancia_facil * CUTBACK_REDUCTION_RATIO)

    sesiones: list[PlannedSession] = []
    for dia in dias_faciles:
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
            purpose=(
                "Descarga: asimilar lo acumulado"
                if distancia_larga < tirada_actual
                else "Construir resistencia de base, progresión gradual"
            ),
        )
    )
    sesiones.sort(key=lambda s: s.day)

    total_km = round(sum(s.distance_km or 0.0 for s in sesiones), 1)

    warnings: list[str] = []
    if pace.n_long == 0:
        warnings.append(
            "Todavía no hay tiradas largas registradas: el ritmo de maratón "
            "mostrado es una referencia genérica, no un dato tuyo."
        )

    semana_sin_trazabilidad = PlannedWeek(
        week_start=week_start,
        week_number=week_number,
        phase=phase,
        sessions=tuple(sesiones),
        total_km=total_km,
        applied_rules=(),
        pace_used=pace,
        warnings=tuple(warnings),
    )

    applied_rules: list[AppliedRule] = [
        check_hr1_session_cap(s, historial, week_start) for s in sesiones
    ]
    applied_rules.append(check_hr3_intensity_distribution(semana_sin_trazabilidad))

    semana = replace(semana_sin_trazabilidad, applied_rules=tuple(applied_rules))

    ctx = Context(activities=historial, today=week_start)
    return validar(semana, ctx)
