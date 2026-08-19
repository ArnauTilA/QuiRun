"""Tests de las restricciones duras (HR-1, HR-2, HR-3) y límites adicionales.

Ver CLAUDE.md, sección "Restricciones duras (inviolables)", y SPEC.md,
sección 9. Se escriben ANTES de implementar quirun/rules/hard.py,
quirun/planner/generator.py y quirun/planner/validator.py: deben fallar
hasta que esas piezas existan.
"""

from datetime import date, timedelta

import pytest

from quirun.models import (
    Activity,
    Goal,
    Phase,
    PlannedSession,
    PlannedWeek,
    Profile,
    SessionType,
    Zone,
)
from quirun.planner.generator import generar_semana
from quirun.planner.validator import HardConstraintViolation, validar
from quirun.rules.hard import check_hr1_session_cap, check_hr3_intensity_distribution

TODAY = date(2026, 8, 19)


def _activity(
    days_ago: int,
    distance_km: float,
    session_type: SessionType = SessionType.EASY,
) -> Activity:
    return Activity(
        date=TODAY - timedelta(days=days_ago),
        distance_km=distance_km,
        duration_s=int(distance_km * 330),  # ritmo ficticio ~5:30/km
        session_type=session_type,
    )


def _session(
    day: int,
    session_type: SessionType,
    distance_km: float,
    zone: Zone = Zone.EASY,
) -> PlannedSession:
    return PlannedSession(
        day=day,
        session_type=session_type,
        distance_km=distance_km,
        duration_min=None,
        zone=zone,
        description="",
        purpose="test",
    )


def _week(sessions: tuple[PlannedSession, ...]) -> PlannedWeek:
    return PlannedWeek(
        week_start=TODAY,
        week_number=1,
        phase=Phase.BASE,
        sessions=sessions,
        total_km=sum(s.distance_km or 0 for s in sessions),
        applied_rules=(),
        fitness_used=None,  # type: ignore[arg-type]
        warnings=(),
    )


def _profile() -> Profile:
    return Profile(available_days=frozenset(range(7)))


def _goal() -> Goal:
    return Goal(race_date=TODAY + timedelta(weeks=20))


# ---------------------------------------------------------------------------
# HR-1 — techo de sesión individual
# ---------------------------------------------------------------------------


def test_hr1_sesion_al_111_por_ciento_del_maximo_30d_es_rechazada_o_recortada() -> None:
    historial = [_activity(days_ago=5, distance_km=20.0)]
    propuesta = _session(6, SessionType.LONG, distance_km=20.0 * 1.11)

    resultado = check_hr1_session_cap(propuesta, historial, today=TODAY)

    assert resultado.triggered is True


def test_hr1_sin_actividades_en_la_ventana_techo_es_8km() -> None:
    propuesta = _session(6, SessionType.LONG, distance_km=9.0)

    resultado = check_hr1_session_cap(propuesta, [], today=TODAY)

    assert resultado.triggered is True
    assert "8" in resultado.reason


def test_hr1_actividad_de_hace_31_dias_no_cuenta_para_la_ventana() -> None:
    historial = [_activity(days_ago=31, distance_km=30.0)]
    propuesta = _session(6, SessionType.LONG, distance_km=15.0)

    resultado = check_hr1_session_cap(propuesta, historial, today=TODAY)

    assert resultado.triggered is True


# ---------------------------------------------------------------------------
# HR-2 — re-anclaje, nunca recuperación
# ---------------------------------------------------------------------------


def test_hr2_sesiones_perdidas_no_aparecen_en_semanas_posteriores() -> None:
    """generar_semana() no recibe ningún plan previo: no hay nada que "recuperar"."""
    historial = [_activity(days_ago=10, distance_km=10.0)]

    semana = generar_semana(historial, _goal(), _profile(), week_start=TODAY)

    assert not any("recover" in r.rule_id.lower() for r in semana.applied_rules)


# ---------------------------------------------------------------------------
# HR-3 — distribución de intensidad
# ---------------------------------------------------------------------------


def test_hr3_volumen_facil_menor_75_por_ciento_es_rechazado() -> None:
    semana = _week((
        _session(0, SessionType.EASY, 5.0),
        _session(2, SessionType.QUALITY, 10.0, zone=Zone.THRESHOLD),
    ))

    resultado = check_hr3_intensity_distribution(semana)

    assert resultado.triggered is True


def test_hr3_tres_sesiones_de_calidad_es_rechazado() -> None:
    semana = _week((
        _session(0, SessionType.QUALITY, 8.0, zone=Zone.THRESHOLD),
        _session(2, SessionType.QUALITY, 8.0, zone=Zone.THRESHOLD),
        _session(4, SessionType.QUALITY, 8.0, zone=Zone.THRESHOLD),
        _session(6, SessionType.EASY, 30.0),
    ))

    resultado = check_hr3_intensity_distribution(semana)

    assert resultado.triggered is True


def test_hr3_dos_calidades_con_menos_48h_entre_ellas_es_rechazado() -> None:
    semana = _week((
        _session(0, SessionType.QUALITY, 8.0, zone=Zone.THRESHOLD),
        _session(1, SessionType.QUALITY, 8.0, zone=Zone.THRESHOLD),
        _session(4, SessionType.EASY, 30.0),
    ))

    resultado = check_hr3_intensity_distribution(semana)

    assert resultado.triggered is True


# ---------------------------------------------------------------------------
# Límites adicionales
# ---------------------------------------------------------------------------


def test_limite_volumen_semanal_mayor_70km_es_rechazado() -> None:
    semana = _week(tuple(_session(d, SessionType.EASY, 15.0) for d in range(5)))

    with pytest.raises(HardConstraintViolation):
        validar(semana, ctx=None)


def test_limite_mas_de_5_dias_de_carrera_es_rechazado() -> None:
    semana = _week(tuple(_session(d, SessionType.EASY, 8.0) for d in range(6)))

    with pytest.raises(HardConstraintViolation):
        validar(semana, ctx=None)


def test_limite_tirada_larga_mayor_32km_es_rechazada() -> None:
    semana = _week((_session(6, SessionType.LONG, 33.0),))

    with pytest.raises(HardConstraintViolation):
        validar(semana, ctx=None)
