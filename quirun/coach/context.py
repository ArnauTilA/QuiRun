"""Construye el bloque de contexto que se inyecta en el chat con el LLM.

De presentación, igual que dashboard.py: no decide nada. Traduce a texto
legible el estado que el motor de reglas ya calculó, para que el LLM lo use
como única fuente de verdad. Ver CLAUDE.md: "El motor determinista decide.
El LLM interpreta y explica. Nunca al revés."
"""

from datetime import date

from quirun.models import Activity, Goal, PlannedWeek, Profile, TrajectoryCheck

_DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]

_VENTANA_HISTORIAL_DIAS = 60


def _formatear_pace(pace_s_km: float) -> str:
    minutos = int(pace_s_km // 60)
    segundos = int(round(pace_s_km % 60))
    return f"{minutos}:{segundos:02d}/km"


def _formatear_semana(semana: PlannedWeek) -> str:
    lineas = [
        f"Semana {semana.week_number}/30 (fase {semana.phase.value}, "
        f"empieza el {semana.week_start.isoformat()})"
    ]
    for sesion in semana.sessions:
        distancia = f"{sesion.distance_km:.1f} km" if sesion.distance_km else "sin distancia fija"
        lineas.append(
            f"  - {_DIAS[sesion.day]}: {sesion.description} [{sesion.session_type.value}, "
            f"{distancia}] — {sesion.purpose}"
        )
    lineas.append(f"  Total semanal: {semana.total_km:.1f} km")

    reglas_activas = [r for r in semana.applied_rules if r.triggered]
    if reglas_activas:
        lineas.append("  Reglas que han actuado sobre esta semana:")
        for regla in reglas_activas:
            lineas.append(f"    [{regla.rule_id}] {regla.reason} -> {regla.effect}")

    for aviso in semana.warnings:
        lineas.append(f"  Aviso del sistema: {aviso}")

    return "\n".join(lineas)


def _formatear_historial(historial: list[Activity], today: date) -> str:
    recientes = sorted(
        (a for a in historial if (today - a.date).days <= _VENTANA_HISTORIAL_DIAS),
        key=lambda a: a.date,
    )
    if not recientes:
        return "  Sin sesiones registradas todavía."

    lineas = []
    for actividad in recientes:
        marcas = []
        if actividad.rpe is not None:
            marcas.append(f"RPE {actividad.rpe}")
        if actividad.pain_flag:
            nota = f" ({actividad.pain_note})" if actividad.pain_note else ""
            marcas.append(f"DOLOR{nota}")
        sufijo = f" — {', '.join(marcas)}" if marcas else ""
        lineas.append(
            f"  {actividad.date.isoformat()}: {actividad.distance_km:.1f} km a "
            f"{_formatear_pace(actividad.pace_s_per_km)} ({actividad.session_type.value}){sufijo}"
        )
    return "\n".join(lineas)


def build_context_text(
    profile: Profile,
    goal: Goal,
    historial: list[Activity],
    semana_actual: PlannedWeek,
    trayectoria: TrajectoryCheck,
    today: date,
) -> str:
    """Todo lo que el LLM necesita saber del usuario, en texto plano.

    Se construye una vez al arrancar `quirun chat`: es una foto fija de la
    sesión (ver quirun/coach/chat.py sobre el cacheo del prompt).
    """
    objetivo_ritmo = (
        f"ritmo objetivo: {_formatear_duracion(goal.target_time_s)}"
        if goal.target_time_s
        else "sin marca objetivo — prioridad: terminar sano"
    )

    partes = [
        "=== OBJETIVO ===",
        f"Carrera de {goal.distance_km:.1f} km el {goal.race_date.isoformat()} ({objetivo_ritmo}).",
        "",
        "=== PERFIL ===",
        f"Días disponibles para correr: {[_DIAS[d] for d in sorted(profile.available_days)]}",
        f"Máximo de días de carrera por semana: {profile.max_days_per_week}",
        f"Notas de lesión: {profile.injury_notes or 'ninguna'}",
        "",
        "=== VIABILIDAD DEL OBJETIVO (calculada por el motor, no la reinterpretes) ===",
        f"Estado: {trayectoria.status}",
        trayectoria.message,
        *([trayectoria.suggested_alternative] if trayectoria.suggested_alternative else []),
        "",
        "=== SEMANA ACTUAL (generada por el motor de reglas; explica, no reescribas) ===",
        _formatear_semana(semana_actual),
        "",
        f"=== HISTORIAL DE ENTRENOS (últimos {_VENTANA_HISTORIAL_DIAS} días; hoy es {today.isoformat()}) ===",
        _formatear_historial(historial, today),
    ]
    return "\n".join(partes)


def _formatear_duracion(segundos: int) -> str:
    horas, resto = divmod(segundos, 3600)
    minutos, segs = divmod(resto, 60)
    if horas:
        return f"{horas}:{minutos:02d}:{segs:02d}"
    return f"{minutos}:{segs:02d}"
