"""Tests de las reglas de adaptación R-ADAPT-3 (reentrada) y R-ADAPT-4 (fatiga).

Ver CLAUDE.md P1/P4/P6 y SPEC.md secciones 5 y 9. Se escriben ANTES de
implementar quirun/rules/adapt.py: deben fallar hasta que exista.
"""

from datetime import date, timedelta

from quirun.models import Activity, SkipEvent, SessionType
from quirun.rules.adapt import (
    check_r_adapt_3_reentry,
    check_r_adapt_4_fatigue,
    count_fatigue_signals,
    days_since_last_activity,
    reentry_volume_factor,
)

TODAY = date(2026, 8, 19)


def _activity(
    days_ago: int,
    distance_km: float = 8.0,
    session_type: SessionType = SessionType.EASY,
    rpe: int | None = None,
    duration_s: int | None = None,
) -> Activity:
    return Activity(
        date=TODAY - timedelta(days=days_ago),
        distance_km=distance_km,
        duration_s=duration_s if duration_s is not None else int(distance_km * 330),
        session_type=session_type,
        rpe=rpe,
    )


# ---------------------------------------------------------------------------
# R-ADAPT-3 — reentrada tras días sin correr
# ---------------------------------------------------------------------------


def test_dias_sin_correr_cuenta_desde_la_ultima_actividad() -> None:
    historial = [_activity(days_ago=10), _activity(days_ago=25)]

    assert days_since_last_activity(historial, today=TODAY) == 10


def test_dias_sin_correr_sin_historial_es_none() -> None:
    assert days_since_last_activity([], today=TODAY) is None


def test_reentry_factor_menos_de_7_dias_no_reduce() -> None:
    factor, _ = reentry_volume_factor(6)
    assert factor == 1.0


def test_reentry_factor_7_a_13_dias_reduce_al_75_por_ciento() -> None:
    factor_bajo, _ = reentry_volume_factor(7)
    factor_alto, _ = reentry_volume_factor(13)

    assert factor_bajo == 0.75
    assert factor_alto == 0.75


def test_reentry_factor_14_a_27_dias_reduce_al_60_por_ciento() -> None:
    factor_bajo, _ = reentry_volume_factor(14)
    factor_alto, _ = reentry_volume_factor(27)

    assert factor_bajo == 0.60
    assert factor_alto == 0.60


def test_reentry_factor_28_dias_o_mas_es_recalibracion_completa() -> None:
    factor, descripcion = reentry_volume_factor(28)

    assert factor is None
    assert "recalibr" in descripcion.lower()


def test_r_adapt_3_no_se_dispara_con_pocos_dias_sin_correr() -> None:
    historial = [_activity(days_ago=3)]

    resultado = check_r_adapt_3_reentry(historial, today=TODAY)

    assert resultado.triggered is False


def test_r_adapt_3_se_dispara_al_10mo_dia_sin_correr() -> None:
    historial = [_activity(days_ago=10)]

    resultado = check_r_adapt_3_reentry(historial, today=TODAY)

    assert resultado.triggered is True
    assert resultado.rule_id == "R-ADAPT-3"
    assert "75" in resultado.effect


def test_r_adapt_3_se_dispara_a_las_3_semanas_sin_correr() -> None:
    historial = [_activity(days_ago=20)]

    resultado = check_r_adapt_3_reentry(historial, today=TODAY)

    assert resultado.triggered is True
    assert "60" in resultado.effect


def test_r_adapt_3_parón_de_28_dias_pide_recalibracion_completa() -> None:
    historial = [_activity(days_ago=30)]

    resultado = check_r_adapt_3_reentry(historial, today=TODAY)

    assert resultado.triggered is True
    assert "recalibr" in resultado.effect.lower()


def test_r_adapt_3_usuario_nuevo_sin_historial_no_es_reentrada() -> None:
    """Sin historial no hay "vuelta": es el día uno, ya cubierto por la calibración normal."""
    resultado = check_r_adapt_3_reentry([], today=TODAY)

    assert resultado.triggered is False


# ---------------------------------------------------------------------------
# R-ADAPT-4 — señales de fatiga
# ---------------------------------------------------------------------------


def test_senal_fatiga_rpe_alto_en_sesion_facil_cuenta() -> None:
    historial = [_activity(days_ago=2, rpe=7, session_type=SessionType.EASY)]

    assert count_fatigue_signals(historial, [], today=TODAY) == 1


def test_senal_fatiga_rpe_bajo_en_sesion_facil_no_cuenta() -> None:
    historial = [_activity(days_ago=2, rpe=4, session_type=SessionType.EASY)]

    assert count_fatigue_signals(historial, [], today=TODAY) == 0


def test_senal_fatiga_ritmo_degradado_mas_5_por_ciento_cuenta() -> None:
    # Base de 4 semanas a ~330 s/km; una sesión reciente notablemente más lenta.
    historial = [
        _activity(days_ago=20, distance_km=8.0, duration_s=8 * 330),
        _activity(days_ago=15, distance_km=8.0, duration_s=8 * 330),
        _activity(days_ago=2, distance_km=8.0, duration_s=8 * 360),  # ~9% más lento
    ]

    assert count_fatigue_signals(historial, [], today=TODAY) == 1


def test_senal_fatiga_sesion_saltada_por_cansancio_cuenta() -> None:
    saltos = [SkipEvent(date=TODAY - timedelta(days=3), reason="cansancio")]

    assert count_fatigue_signals([], saltos, today=TODAY) == 1


def test_senal_fatiga_sesion_saltada_por_otro_motivo_no_cuenta() -> None:
    saltos = [SkipEvent(date=TODAY - timedelta(days=3), reason="trabajo")]

    assert count_fatigue_signals([], saltos, today=TODAY) == 0


def test_senales_fuera_de_la_ventana_de_2_semanas_no_cuentan() -> None:
    historial = [_activity(days_ago=20, rpe=8, session_type=SessionType.EASY)]

    assert count_fatigue_signals(historial, [], today=TODAY) == 0


def test_r_adapt_4_no_se_dispara_con_menos_de_3_senales() -> None:
    historial = [
        _activity(days_ago=2, rpe=7, session_type=SessionType.EASY),
        _activity(days_ago=5, rpe=8, session_type=SessionType.EASY),
    ]

    resultado = check_r_adapt_4_fatigue(historial, [], today=TODAY)

    assert resultado.triggered is False


def test_r_adapt_4_se_dispara_con_3_senales_en_2_semanas() -> None:
    historial = [
        _activity(days_ago=1, rpe=7, session_type=SessionType.EASY),
        _activity(days_ago=4, rpe=8, session_type=SessionType.EASY),
        _activity(days_ago=8, rpe=9, session_type=SessionType.EASY),
    ]

    resultado = check_r_adapt_4_fatigue(historial, [], today=TODAY)

    assert resultado.triggered is True
    assert resultado.rule_id == "R-ADAPT-4"
    assert "60" in resultado.effect
