"""CLI de QuiRun. Ver SPEC.md sección 8.

`quirun why` funciona sin LLM: imprime `applied_rules` en formato legible.
La capa LLM (fase posterior) lo hará conversacional; la trazabilidad ya
existe desde el día uno.
"""

import sqlite3
import sys
import webbrowser
from datetime import date, timedelta

import typer

if sys.platform == "win32":
    # La consola de Windows suele usar un codepage heredado (p.ej. cp850) que
    # rompe los acentos y la 'ñ'. Forzar UTF-8 en la salida evita el mojibake.
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
        sys.stderr.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    except (AttributeError, ValueError):
        pass
from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table

from quirun.coach.chat import DEFAULT_MODEL, build_system_blocks, run_chat_loop
from quirun.coach.context import build_context_text
from quirun.dashboard import render_dashboard
from quirun.fitness.pace import estimate_pace
from quirun.models import Activity, Goal, PlannedWeek, Profile, SessionType
from quirun.planner.generator import generar_semana
from quirun.planner.validator import HardConstraintViolation
from quirun.rules.progression import current_long_run_km
from quirun.storage import (
    add_activity,
    default_db_path,
    get_connection,
    load_activities,
    load_goal,
    load_profile,
    save_goal,
    save_profile,
)
from quirun.trajectory import check_trajectory

# Clave de Anthropic: primero ~/.quirun/.env (uso normal, funciona desde
# cualquier directorio), luego un .env en el directorio de trabajo (cómodo
# en desarrollo). Si ninguno existe, load_dotenv no hace nada y se sigue
# leyendo la variable de entorno normal si ya está definida.
load_dotenv(default_db_path().parent / ".env")
load_dotenv()

app = typer.Typer(help="QuiRun — entrenador de running por CLI")
console = Console()

_DISTANCIAS_CONOCIDAS = {
    "maraton": 42.195,
    "marathon": 42.195,
    "media": 21.0975,
    "media_maraton": 21.0975,
    "half": 21.0975,
    "10k": 10.0,
    "5k": 5.0,
}


def _monday_of(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _parse_duration(texto: str) -> int:
    """Acepta 'MM:SS' o 'H:MM:SS' y devuelve segundos."""
    partes = [int(p) for p in texto.split(":")]
    if len(partes) == 2:
        minutos, segundos = partes
        return minutos * 60 + segundos
    if len(partes) == 3:
        horas, minutos, segundos = partes
        return horas * 3600 + minutos * 60 + segundos
    raise typer.BadParameter("Formato de tiempo esperado: MM:SS o H:MM:SS")


def _parse_distancia(texto: str) -> float:
    clave = texto.strip().lower().replace("-", "_")
    if clave in _DISTANCIAS_CONOCIDAS:
        return _DISTANCIAS_CONOCIDAS[clave]
    try:
        return float(texto)
    except ValueError as exc:
        raise typer.BadParameter(
            "Distancia no reconocida. Usa un número en km o: maraton, media, 10k, 5k"
        ) from exc


def _requerir_perfil_y_objetivo(conn: sqlite3.Connection) -> tuple[Profile, Goal]:
    profile = load_profile(conn)
    goal = load_goal(conn)
    if profile is None or goal is None:
        console.print(
            "[yellow]Aún no hay perfil u objetivo configurado. "
            "Ejecuta 'quirun init' y 'quirun goal set' primero.[/yellow]"
        )
        raise typer.Exit(code=1)
    return profile, goal


@app.command()
def init() -> None:
    """Configura el perfil: días disponibles y restricciones."""
    console.print("Días disponibles para correr (0=lunes .. 6=domingo), separados por comas.")
    dias_raw = typer.prompt("Días", default="0,1,3,5,6")
    dias = frozenset(int(d.strip()) for d in dias_raw.split(",") if d.strip() != "")
    max_dias = typer.prompt("Máximo de días de carrera por semana", default=5, type=int)
    notas = typer.prompt("Notas sobre lesiones (opcional)", default="", show_default=False)

    profile = Profile(available_days=dias, max_days_per_week=max_dias, injury_notes=notas)

    conn = get_connection()
    save_profile(conn, profile)
    conn.close()

    console.print("[green]Perfil guardado.[/green]")


@app.command("goal")
def goal_set(
    fecha: str = typer.Option(..., "--date", help="Fecha de la carrera, ISO (YYYY-MM-DD)"),
    distancia: str = typer.Option(
        "maraton", "--distance", help="Distancia: km numérico o maraton/media/10k/5k"
    ),
    tiempo_objetivo: str | None = typer.Option(
        None, "--target-time", help="Tiempo objetivo, H:MM:SS (opcional: 'terminar sano')"
    ),
) -> None:
    """Fija el objetivo de carrera."""
    race_date = date.fromisoformat(fecha)
    distance_km = _parse_distancia(distancia)
    target_time_s = _parse_duration(tiempo_objetivo) if tiempo_objetivo else None

    goal = Goal(race_date=race_date, distance_km=distance_km, target_time_s=target_time_s)

    conn = get_connection()
    save_goal(conn, goal)
    conn.close()

    console.print(f"[green]Objetivo guardado: {distance_km:.1f} km el {race_date.isoformat()}.[/green]")


@app.command()
def log(
    km: float = typer.Option(..., "--km", help="Distancia en km"),
    tiempo: str = typer.Option(..., "--time", help="Duración, MM:SS o H:MM:SS"),
    rpe: int | None = typer.Option(None, "--rpe", help="Esfuerzo percibido 1-10"),
    tipo: str = typer.Option("easy", "--type", help="easy/long/quality/strength"),
    fecha: str | None = typer.Option(None, "--date", help="ISO, por defecto hoy"),
    dolor: bool = typer.Option(False, "--pain", help="¿Hubo dolor?"),
    nota_dolor: str = typer.Option("", "--pain-note", help="Dónde y cómo fue el dolor"),
    notas: str = typer.Option("", "--notes", help="Notas libres"),
) -> None:
    """Registra una sesión realmente ejecutada."""
    activity = Activity(
        date=date.fromisoformat(fecha) if fecha else date.today(),
        distance_km=km,
        duration_s=_parse_duration(tiempo),
        session_type=SessionType(tipo),
        rpe=rpe,
        pain_flag=dolor,
        pain_note=nota_dolor,
        notes=notas,
    )

    conn = get_connection()
    add_activity(conn, activity)
    conn.close()

    console.print(f"[green]Registrado: {km:.1f} km el {activity.date.isoformat()}.[/green]")

    if dolor:
        console.print(
            "[yellow]Has marcado dolor. Si persiste, recorta carga y consulta a un profesional. "
            "QuiRun no diagnostica.[/yellow]"
        )


def _semana_actual(conn: sqlite3.Connection, next_week: bool) -> PlannedWeek:
    profile, goal = _requerir_perfil_y_objetivo(conn)
    historial = load_activities(conn)

    week_start = _monday_of(date.today())
    if next_week:
        week_start += timedelta(days=7)

    try:
        return generar_semana(historial, goal, profile, week_start=week_start)
    except HardConstraintViolation as exc:
        console.print(f"[red]No se pudo generar una semana válida: {exc}[/red]")
        raise typer.Exit(code=1) from exc


@app.command()
def week(
    next_: bool = typer.Option(False, "--next", help="Generar la semana siguiente"),
) -> None:
    """Muestra la semana actual (o la siguiente, con --next)."""
    conn = get_connection()
    semana = _semana_actual(conn, next_week=next_)
    conn.close()

    tabla = Table(title=f"Semana {semana.week_number} — {semana.phase.value} ({semana.week_start})")
    tabla.add_column("Día")
    tabla.add_column("Sesión")
    tabla.add_column("Descripción")
    tabla.add_column("Motivo")

    dias_nombre = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]
    for sesion in semana.sessions:
        tabla.add_row(
            dias_nombre[sesion.day], sesion.session_type.value, sesion.description, sesion.purpose
        )

    console.print(tabla)
    console.print(f"Total: {semana.total_km:.1f} km")

    for aviso in semana.warnings:
        console.print(f"[yellow]{aviso}[/yellow]")


@app.command()
def why() -> None:
    """Explica por qué la semana actual es como es (lee applied_rules)."""
    conn = get_connection()
    semana = _semana_actual(conn, next_week=False)
    conn.close()

    tabla = Table(title=f"Reglas aplicadas — semana {semana.week_number}")
    tabla.add_column("Regla")
    tabla.add_column("¿Activada?")
    tabla.add_column("Motivo")

    for regla in semana.applied_rules:
        tabla.add_row(regla.rule_id, "sí" if regla.triggered else "no", regla.reason)

    console.print(tabla)


def _semanas_restantes(goal: Goal, hoy: date) -> int:
    dias = (goal.race_date - hoy).days
    if dias <= 0:
        return 0
    return -(-dias // 7)  # ceil sin importar math


@app.command()
def status() -> None:
    """Forma actual, fase del plan y viabilidad de llegar a tiempo."""
    conn = get_connection()
    profile, goal = _requerir_perfil_y_objetivo(conn)
    historial = load_activities(conn)
    conn.close()

    hoy = date.today()
    semana = generar_semana(historial, goal, profile, week_start=_monday_of(hoy))
    tirada_actual = current_long_run_km(historial, hoy)
    trayectoria = check_trajectory(tirada_actual, _semanas_restantes(goal, hoy))

    console.print(f"Semana {semana.week_number}/30 · fase {semana.phase.value}")
    console.print(f"Tirada larga actual: {tirada_actual:.1f} km")
    if semana.pace_used.long_pace_s_km is not None:
        m = int(semana.pace_used.long_pace_s_km // 60)
        s = int(round(semana.pace_used.long_pace_s_km % 60))
        console.print(f"Ritmo reciente en tirada larga: {m}:{s:02d}/km")

    color = {"on_track": "green", "tight": "yellow", "unrealistic": "red"}[trayectoria.status]
    console.print(f"[{color}]{trayectoria.message}[/{color}]")
    if trayectoria.suggested_alternative:
        console.print(f"[yellow]{trayectoria.suggested_alternative}[/yellow]")


@app.command()
def dashboard(
    abrir: bool = typer.Option(True, "--open/--no-open", help="Abrir el dashboard en el navegador"),
) -> None:
    """Genera un dashboard HTML local: progreso, historial completo y próximas semanas."""
    conn = get_connection()
    profile, goal = _requerir_perfil_y_objetivo(conn)
    historial = load_activities(conn)
    conn.close()

    hoy = date.today()
    pace = estimate_pace(historial, today=hoy)
    lunes_actual = _monday_of(hoy)
    tirada_actual = current_long_run_km(historial, hoy)
    trayectoria = check_trajectory(tirada_actual, _semanas_restantes(goal, hoy))

    try:
        semana_actual = generar_semana(historial, goal, profile, week_start=lunes_actual)
        semana_siguiente = generar_semana(
            historial, goal, profile, week_start=lunes_actual + timedelta(days=7)
        )
    except HardConstraintViolation as exc:
        console.print(f"[red]No se pudo generar el dashboard: {exc}[/red]")
        raise typer.Exit(code=1) from exc

    contenido_html = render_dashboard(
        profile, goal, historial, pace, trayectoria, semana_actual, semana_siguiente, hoy
    )

    ruta = default_db_path().parent / "dashboard.html"
    ruta.write_text(contenido_html, encoding="utf-8")

    console.print(f"[green]Dashboard generado en {ruta}[/green]")

    if abrir:
        webbrowser.open(ruta.as_uri())


@app.command()
def chat(
    model: str = typer.Option(
        DEFAULT_MODEL, "--model", help="Modelo de Anthropic a usar (por defecto, el más capaz)"
    ),
) -> None:
    """Chatea con tu entrenador QuiRun: conoce tu historial, objetivo y plan, no los cambia."""
    conn = get_connection()
    profile, goal = _requerir_perfil_y_objetivo(conn)
    historial = load_activities(conn)
    conn.close()

    hoy = date.today()
    try:
        semana_actual = generar_semana(historial, goal, profile, week_start=_monday_of(hoy))
    except HardConstraintViolation as exc:
        console.print(f"[red]No se pudo generar la semana actual: {exc}[/red]")
        raise typer.Exit(code=1) from exc

    tirada_actual = current_long_run_km(historial, hoy)
    trayectoria = check_trajectory(tirada_actual, _semanas_restantes(goal, hoy))

    contexto = build_context_text(profile, goal, historial, semana_actual, trayectoria, hoy)
    system_blocks = build_system_blocks(contexto)

    run_chat_loop(console, system_blocks, model=model)


if __name__ == "__main__":
    app()
