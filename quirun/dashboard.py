"""Dashboard HTML local. Ver SPEC.md, Hito 3, punto 13.

Genera una página HTML autocontenida (sin dependencias externas, sin
servidor) a partir del estado real: perfil, objetivo, historial completo,
estimación de forma y las próximas 1-2 semanas de plan. Es una vista de
solo lectura — registrar sesiones sigue siendo cosa de `quirun log`.

Todo este módulo es formateo puro: recibe datos ya calculados por las
capas de reglas/fitness/planner y produce texto. No accede a storage.
"""

import html
from datetime import date, timedelta

from quirun.models import Activity, Goal, PaceEstimate, PlannedWeek, Profile, TrajectoryCheck
from quirun.planner.generator import generar_semana
from quirun.planner.validator import HardConstraintViolation

_NOMBRES_DIA = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
_TRAYECTORIA_ES = {
    "on_track": ("var(--good)", "Con margen"),
    "tight": ("var(--ok)", "Justo"),
    "unrealistic": ("var(--warn)", "No da tiempo"),
}


def _esc(texto: str) -> str:
    return html.escape(texto, quote=True)


def _formatear_ritmo(segundos_por_km: float) -> str:
    if segundos_por_km == float("inf") or segundos_por_km <= 0:
        return "—"
    minutos = int(segundos_por_km // 60)
    segundos = int(round(segundos_por_km % 60))
    if segundos == 60:
        minutos += 1
        segundos = 0
    return f"{minutos}:{segundos:02d}/km"

def _formatear_rango_ritmo(rango: tuple[float, float]) -> str:
    lento, rapido = rango
    return f"{_formatear_ritmo(lento)} – {_formatear_ritmo(rapido)}"


def _formatear_duracion(segundos: int) -> str:
    horas, resto = divmod(segundos, 3600)
    minutos, segs = divmod(resto, 60)
    if horas:
        return f"{horas}:{minutos:02d}:{segs:02d}"
    return f"{minutos}:{segs:02d}"


def _formatear_tiempo_objetivo(goal: Goal) -> str:
    if goal.target_time_s is None:
        return "terminar sano"
    return _formatear_duracion(goal.target_time_s)


def _color_rpe(rpe: int) -> str:
    if rpe <= 4:
        return "var(--good)"
    if rpe <= 6:
        return "var(--ok)"
    return "var(--warn)"


def _volumen_semanal_comparado(
    activities: list[Activity],
    goal: Goal,
    profile: Profile,
    hoy: date,
    n_semanas: int = 12,
) -> list[tuple[str, float, float]]:
    """(etiqueta, km reales, km planificados) por semana, últimas `n_semanas`.

    Lo "planificado" de una semana pasada se reconstruye llamando a
    generar_semana() solo con el historial anterior a esa semana (HR-2: no
    se guarda ningún plan, así que no hay nada que leer — se recalcula).
    Usa el objetivo y el perfil ACTUALES incluso para semanas pasadas: no
    se guarda un histórico de objetivos/perfiles anteriores (P7).
    """
    lunes_actual = hoy - timedelta(days=hoy.weekday())
    semanas = [lunes_actual - timedelta(weeks=i) for i in range(n_semanas - 1, -1, -1)]

    resultado: list[tuple[str, float, float]] = []
    for lunes in semanas:
        domingo = lunes + timedelta(days=6)
        real = sum(a.distance_km for a in activities if lunes <= a.date <= domingo)

        historial_previo = [a for a in activities if a.date < lunes]
        try:
            planificado = generar_semana(historial_previo, goal, profile, week_start=lunes).total_km
        except HardConstraintViolation:
            planificado = 0.0

        resultado.append((lunes.strftime("%d/%m"), round(real, 1), round(planificado, 1)))
    return resultado


def _bar_chart_comparativo_svg(datos: list[tuple[str, float, float]]) -> str:
    if not datos or all(real == 0 and plan == 0 for _, real, plan in datos):
        return "<p class='vacio'>Todavía no hay suficiente historial para ver una tendencia.</p>"

    alto = 150
    ancho_barra, gap_par, gap_grupo = 12, 3, 14
    ancho_grupo = ancho_barra * 2 + gap_par
    max_valor = max(max(real, plan) for _, real, plan in datos) or 1.0
    ancho_total = len(datos) * (ancho_grupo + gap_grupo) + gap_grupo

    partes = []
    for i, (etiqueta, real, plan) in enumerate(datos):
        x_grupo = gap_grupo + i * (ancho_grupo + gap_grupo)
        alto_real = (real / max_valor) * (alto - 34) if max_valor > 0 else 0.0
        alto_plan = (plan / max_valor) * (alto - 34) if max_valor > 0 else 0.0
        y_real = alto - 22 - alto_real
        y_plan = alto - 22 - alto_plan
        x_real = x_grupo
        x_plan = x_grupo + ancho_barra + gap_par

        partes.append(
            "<g>"
            f"<title>{_esc(etiqueta)}: {real:.1f} km reales · {plan:.1f} km planificados</title>"
            f'<rect x="{x_real:.1f}" y="{y_real:.1f}" width="{ancho_barra}" height="{alto_real:.1f}" rx="3" class="barra-real" />'
            f'<rect x="{x_plan:.1f}" y="{y_plan:.1f}" width="{ancho_barra}" height="{alto_plan:.1f}" rx="3" class="barra-plan" />'
            f'<text x="{x_grupo + ancho_grupo / 2:.1f}" y="{alto - 6}" class="etiqueta-eje" text-anchor="middle">{_esc(etiqueta)}</text>'
            "</g>"
        )

    leyenda = (
        '<div class="leyenda-chart">'
        '<span><i class="muestra muestra-real"></i>Real</span>'
        '<span><i class="muestra muestra-plan"></i>Planificado</span>'
        "</div>"
    )
    svg = (
        f'<svg viewBox="0 0 {ancho_total} {alto}" class="chart-volumen" role="img" '
        f'aria-label="Volumen semanal: real comparado con planificado">{"".join(partes)}</svg>'
    )
    return leyenda + svg


def _rpe_chart_svg(activities: list[Activity], n: int = 20) -> str:
    con_rpe = [a for a in sorted(activities, key=lambda a: a.date) if a.rpe is not None][-n:]
    if len(con_rpe) < 2:
        return "<p class='vacio'>Todavía no hay suficientes valoraciones (RPE) para ver una tendencia.</p>"

    ancho, alto = 520, 110
    paso_x = (ancho - 24) / (len(con_rpe) - 1)

    puntos = []
    marcas = []
    for i, a in enumerate(con_rpe):
        x = 12 + i * paso_x
        y = alto - 16 - ((a.rpe - 1) / 9) * (alto - 32)  # type: ignore[operator]
        puntos.append(f"{x:.1f},{y:.1f}")
        color = _color_rpe(a.rpe)  # type: ignore[arg-type]
        marcas.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="{color}">'
            f"<title>{a.date.isoformat()} · RPE {a.rpe}</title></circle>"
        )

    linea = f'<polyline points="{" ".join(puntos)}" class="linea-rpe" fill="none" />'
    return (
        f'<svg viewBox="0 0 {ancho} {alto}" class="chart-rpe" role="img" '
        f'aria-label="Evolución del esfuerzo percibido">{linea}{"".join(marcas)}</svg>'
    )


def _fila_log(a: Activity) -> str:
    clase = "fila-dolor" if a.pain_flag else ""
    rpe_html = f'<span class="badge" style="--c: {_color_rpe(a.rpe)}">{a.rpe}</span>' if a.rpe is not None else "—"
    dolor_html = f'<span class="etiqueta-dolor">⚠ {_esc(a.pain_note) or "dolor"}</span>' if a.pain_flag else "—"
    notas = _esc(a.notes) if a.notes else "—"
    return (
        f'<tr class="{clase}">'
        f"<td>{a.date.isoformat()}</td>"
        f"<td>{_esc(a.session_type.value)}</td>"
        f"<td>{a.distance_km:.1f} km</td>"
        f"<td>{_formatear_duracion(a.duration_s)}</td>"
        f"<td>{_formatear_ritmo(a.pace_s_per_km)}</td>"
        f"<td>{rpe_html}</td>"
        f"<td>{dolor_html}</td>"
        f"<td>{notas}</td>"
        f"</tr>"
    )


def _fila_sesion_planificada(dia_idx: int, descripcion: str, purpose: str) -> str:
    return (
        f"<tr><td>{_NOMBRES_DIA[dia_idx]}</td>"
        f"<td>{_esc(descripcion)}</td>"
        f"<td>{_esc(purpose)}</td></tr>"
    )


def _tabla_semana(semana: PlannedWeek) -> str:
    if not semana.sessions:
        return "<p class='vacio'>Sin sesiones planificadas.</p>"
    filas = "".join(
        _fila_sesion_planificada(s.day, s.description, s.purpose)
        for s in sorted(semana.sessions, key=lambda s: s.day)
    )
    return (
        "<table><thead><tr><th>Día</th><th>Sesión</th><th>Motivo</th></tr></thead>"
        f"<tbody>{filas}</tbody></table>"
        f"<p class='total-semana'>Total: {semana.total_km:.1f} km</p>"
    )


def render_dashboard(
    profile: Profile,
    goal: Goal,
    activities: list[Activity],
    pace: PaceEstimate,
    trayectoria: TrajectoryCheck,
    semana_actual: PlannedWeek,
    semana_siguiente: PlannedWeek,
    hoy: date,
) -> str:
    dias_para_carrera = (goal.race_date - hoy).days
    total_km_historico = sum(a.distance_km for a in activities)
    total_sesiones = len(activities)

    ritmo_maraton = (
        _formatear_ritmo(pace.long_pace_s_km) if pace.long_pace_s_km is not None else "—"
    )
    ritmo_facil = (
        _formatear_ritmo(pace.easy_pace_s_km) if pace.easy_pace_s_km is not None else "—"
    )

    aviso_sin_tiradas = ""
    if pace.n_long == 0:
        aviso_sin_tiradas = (
            "<p class='aviso'>Todavía no hay tiradas largas registradas: el ritmo de "
            "maratón de arriba no es un dato tuyo, es un guion. Se sustituye por tu "
            "ritmo real en cuanto registres tu primera tirada larga.</p>"
        )

    color_trayectoria, etiqueta_trayectoria = _TRAYECTORIA_ES[trayectoria.status]

    volumen = _volumen_semanal_comparado(activities, goal, profile, hoy)
    logs_ordenados = sorted(activities, key=lambda a: a.date, reverse=True)
    filas_log = "".join(_fila_log(a) for a in logs_ordenados)

    return f"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8" />
<title>QuiRun — Dashboard</title>
<meta name="viewport" content="width=device-width, initial-scale=1" />
<style>
{_CSS}
</style>
</head>
<body>
<header class="cabecera">
  <div>
    <h1>QuiRun</h1>
    <p class="subtitulo">
      Objetivo: {goal.distance_km:.1f} km el {goal.race_date.isoformat()}
      ({_formatear_tiempo_objetivo(goal)}) · faltan {dias_para_carrera} días
    </p>
  </div>
  <div class="fase-pill">Semana {semana_actual.week_number}/30 · {_esc(semana_actual.phase.value)}</div>
</header>

<section class="tarjetas">
  <div class="tarjeta">
    <span class="tarjeta-etiqueta">Ritmo reciente de tirada larga</span>
    <span class="tarjeta-valor">{ritmo_maraton}</span>
    <span class="tarjeta-nota">proxy de ritmo de maratón, dato real tuyo</span>
  </div>
  <div class="tarjeta">
    <span class="tarjeta-etiqueta">Ritmo fácil reciente</span>
    <span class="tarjeta-valor">{ritmo_facil}</span>
    <span class="tarjeta-nota">media de rodajes, últimas 8 semanas</span>
  </div>
  <div class="tarjeta">
    <span class="tarjeta-etiqueta">Km registrados</span>
    <span class="tarjeta-valor">{total_km_historico:.0f} km</span>
    <span class="tarjeta-nota">{total_sesiones} sesiones</span>
  </div>
  <div class="tarjeta">
    <span class="tarjeta-etiqueta">Esta semana</span>
    <span class="tarjeta-valor">{semana_actual.total_km:.1f} km</span>
    <span class="tarjeta-nota">{len(semana_actual.sessions)} sesiones previstas</span>
  </div>
</section>
{aviso_sin_tiradas}

<section class="bloque">
  <h2>¿Vas a tiempo? <span class="trayectoria-pill" style="--tc: {color_trayectoria}">{etiqueta_trayectoria}</span></h2>
  <p>{trayectoria.message}</p>
  {f"<p class='aviso'>{trayectoria.suggested_alternative}</p>" if trayectoria.suggested_alternative else ""}
  <p class="aviso-suave">
    Tirada larga actual: {trayectoria.current_long_run_km:.1f} km · objetivo: {trayectoria.target_long_run_km:.0f} km ·
    {trayectoria.weeks_remaining} semanas por delante (mínimo estimado para llegar: {trayectoria.weeks_needed_min}).
    Basado en volumen, no en una predicción de ritmo o marca.
  </p>
</section>

<section class="bloque">
  <h2>Progreso — volumen semanal (real vs. planificado)</h2>
  {_bar_chart_comparativo_svg(volumen)}
  <p class="aviso aviso-suave">
    Lo planificado de semanas pasadas se recalcula con tu objetivo y perfil
    actuales, no es lo que se te habría mostrado entonces.
  </p>
</section>

<section class="bloque">
  <h2>Valoraciones — esfuerzo percibido (RPE)</h2>
  {_rpe_chart_svg(activities)}
</section>

<section class="bloque bloque-doble">
  <div>
    <h2>Esta semana</h2>
    {_tabla_semana(semana_actual)}
  </div>
  <div>
    <h2>Semana siguiente <span class="nota-provisional">(provisional)</span></h2>
    {_tabla_semana(semana_siguiente)}
    <p class="aviso aviso-suave">
      No es una promesa: QuiRun no recupera ni arrastra sesiones (HR-2). Esta semana se
      recalculará entera desde tu historial real cuando llegue.
    </p>
  </div>
</section>

<section class="bloque">
  <h2>Historial completo</h2>
  <div class="tabla-scroll">
    <table>
      <thead>
        <tr>
          <th>Fecha</th><th>Tipo</th><th>Km</th><th>Duración</th>
          <th>Ritmo</th><th>RPE</th><th>Dolor</th><th>Notas</th>
        </tr>
      </thead>
      <tbody>{filas_log if filas_log else '<tr><td colspan="8" class="vacio">Sin sesiones registradas todavía.</td></tr>'}</tbody>
    </table>
  </div>
</section>

<footer class="pie">Generado el {hoy.isoformat()} · quirun dashboard</footer>
</body>
</html>
"""


_CSS = """
:root {
  --bg: #f7f7f5;
  --surface: #ffffff;
  --text: #1f2320;
  --text-muted: #5b6560;
  --border: #e2e5e1;
  --accent: #2f7d4f;
  --accent-soft: #e6f2ea;
  --good: #2f9e44;
  --ok: #e8a324;
  --warn: #d9480f;
  --pain-bg: #fdeeee;
  font-family: -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
}
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    --bg: #14171a;
    --surface: #1c2024;
    --text: #e7eae7;
    --text-muted: #9aa39c;
    --border: #2b3036;
    --accent: #58b06e;
    --accent-soft: #1e2f22;
    --pain-bg: #2c1a1a;
  }
}
* { box-sizing: border-box; }
body {
  background: var(--bg);
  color: var(--text);
  margin: 0;
  padding: 24px 32px 48px;
  line-height: 1.45;
}
h1 { margin: 0; font-size: 1.6rem; }
h2 { font-size: 1.05rem; margin: 0 0 12px; color: var(--text); }
.cabecera {
  display: flex; justify-content: space-between; align-items: flex-end;
  flex-wrap: wrap; gap: 12px; margin-bottom: 20px;
}
.subtitulo { color: var(--text-muted); margin: 4px 0 0; font-size: 0.92rem; }
.fase-pill {
  background: var(--accent-soft); color: var(--accent);
  border-radius: 999px; padding: 6px 14px; font-size: 0.85rem; font-weight: 600;
}
.trayectoria-pill {
  background: color-mix(in srgb, var(--tc) 16%, transparent); color: var(--tc);
  border-radius: 999px; padding: 3px 12px; font-size: 0.78rem; font-weight: 600;
  vertical-align: middle; margin-left: 8px;
}
.tarjetas {
  display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 12px; margin-bottom: 8px;
}
.tarjeta {
  background: var(--surface); border: 1px solid var(--border); border-radius: 10px;
  padding: 14px 16px; display: flex; flex-direction: column; gap: 4px;
}
.tarjeta-etiqueta { font-size: 0.78rem; color: var(--text-muted); }
.tarjeta-valor { font-size: 1.3rem; font-weight: 700; }
.tarjeta-nota { font-size: 0.76rem; color: var(--text-muted); }
.bloque {
  background: var(--surface); border: 1px solid var(--border); border-radius: 12px;
  padding: 18px 20px; margin-top: 18px;
}
.bloque-doble { display: grid; grid-template-columns: 1fr 1fr; gap: 24px; }
@media (max-width: 720px) { .bloque-doble { grid-template-columns: 1fr; } }
.nota-provisional { font-weight: 400; color: var(--text-muted); font-size: 0.8rem; }
table { width: 100%; border-collapse: collapse; font-size: 0.88rem; }
th, td { text-align: left; padding: 6px 8px; border-bottom: 1px solid var(--border); }
th { color: var(--text-muted); font-weight: 600; font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.02em; }
.tabla-scroll { max-height: 480px; overflow-y: auto; }
.fila-dolor { background: var(--pain-bg); }
.badge {
  display: inline-block; min-width: 20px; text-align: center; padding: 1px 7px;
  border-radius: 999px; background: var(--c); color: white; font-weight: 700; font-size: 0.78rem;
}
.etiqueta-dolor { color: var(--warn); font-size: 0.82rem; }
.total-semana { color: var(--text-muted); font-size: 0.85rem; margin-top: 8px; }
.aviso {
  background: var(--accent-soft); border-radius: 10px; padding: 10px 14px;
  font-size: 0.85rem; color: var(--text); margin: 12px 0 0;
}
.aviso-suave { background: transparent; padding: 8px 0 0; color: var(--text-muted); }
.vacio { color: var(--text-muted); font-size: 0.85rem; }
.chart-volumen, .chart-rpe { width: 100%; height: auto; max-width: 620px; }
.etiqueta-eje { font-size: 8px; fill: var(--text-muted); }
.barra-real { fill: var(--accent); }
.barra-plan { fill: var(--text-muted); opacity: 0.35; }
.leyenda-chart { display: flex; gap: 16px; font-size: 0.78rem; color: var(--text-muted); margin-bottom: 8px; }
.leyenda-chart .muestra {
  display: inline-block; width: 10px; height: 10px; border-radius: 3px;
  margin-right: 5px; vertical-align: middle;
}
.muestra-real { background: var(--accent); }
.muestra-plan { background: var(--text-muted); opacity: 0.35; }
.linea-rpe { stroke: var(--accent); stroke-width: 2; }
.pie { margin-top: 28px; color: var(--text-muted); font-size: 0.78rem; text-align: center; }
"""
