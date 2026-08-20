"""Capa de persistencia SQLite. La única parte de QuiRun con efectos secundarios.

La lógica de reglas (quirun/rules, quirun/planner, quirun/fitness) es pura y
nunca importa este módulo. Este módulo solo lee/escribe filas y las traduce
a/desde los dataclasses de quirun.models.
"""

import sqlite3
from datetime import date
from pathlib import Path

from quirun.models import Activity, Goal, Profile, SessionType

_SCHEMA = """
CREATE TABLE IF NOT EXISTS profile (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    available_days TEXT NOT NULL,
    max_days_per_week INTEGER NOT NULL,
    injury_notes TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS goal (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    race_date TEXT NOT NULL,
    distance_km REAL NOT NULL,
    target_time_s INTEGER
);

CREATE TABLE IF NOT EXISTS activities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL,
    distance_km REAL NOT NULL,
    duration_s INTEGER NOT NULL,
    session_type TEXT NOT NULL,
    rpe INTEGER,
    pain_flag INTEGER NOT NULL DEFAULT 0,
    pain_note TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT ''
);
"""


def default_db_path() -> Path:
    directorio = Path.home() / ".quirun"
    directorio.mkdir(parents=True, exist_ok=True)
    return directorio / "quirun.db"


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path or default_db_path())
    conn.executescript(_SCHEMA)
    return conn


def save_profile(conn: sqlite3.Connection, profile: Profile) -> None:
    dias = ",".join(str(d) for d in sorted(profile.available_days))
    conn.execute(
        """
        INSERT INTO profile (id, available_days, max_days_per_week, injury_notes)
        VALUES (1, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            available_days = excluded.available_days,
            max_days_per_week = excluded.max_days_per_week,
            injury_notes = excluded.injury_notes
        """,
        (dias, profile.max_days_per_week, profile.injury_notes),
    )
    conn.commit()


def load_profile(conn: sqlite3.Connection) -> Profile | None:
    fila = conn.execute(
        "SELECT available_days, max_days_per_week, injury_notes FROM profile WHERE id = 1"
    ).fetchone()
    if fila is None:
        return None
    dias_raw, max_dias, notas = fila
    dias = frozenset(int(d) for d in dias_raw.split(",") if d != "")
    return Profile(available_days=dias, max_days_per_week=max_dias, injury_notes=notas)


def save_goal(conn: sqlite3.Connection, goal: Goal) -> None:
    conn.execute(
        """
        INSERT INTO goal (id, race_date, distance_km, target_time_s)
        VALUES (1, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            race_date = excluded.race_date,
            distance_km = excluded.distance_km,
            target_time_s = excluded.target_time_s
        """,
        (goal.race_date.isoformat(), goal.distance_km, goal.target_time_s),
    )
    conn.commit()


def load_goal(conn: sqlite3.Connection) -> Goal | None:
    fila = conn.execute(
        "SELECT race_date, distance_km, target_time_s FROM goal WHERE id = 1"
    ).fetchone()
    if fila is None:
        return None
    race_date_raw, distancia, tiempo_objetivo = fila
    return Goal(
        race_date=date.fromisoformat(race_date_raw),
        distance_km=distancia,
        target_time_s=tiempo_objetivo,
    )


def add_activity(conn: sqlite3.Connection, activity: Activity) -> None:
    conn.execute(
        """
        INSERT INTO activities
            (date, distance_km, duration_s, session_type, rpe, pain_flag, pain_note, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            activity.date.isoformat(),
            activity.distance_km,
            activity.duration_s,
            activity.session_type.value,
            activity.rpe,
            int(activity.pain_flag),
            activity.pain_note,
            activity.notes,
        ),
    )
    conn.commit()


def load_activities(conn: sqlite3.Connection, since: date | None = None) -> list[Activity]:
    if since is not None:
        filas = conn.execute(
            "SELECT date, distance_km, duration_s, session_type, rpe, pain_flag, pain_note, notes "
            "FROM activities WHERE date >= ? ORDER BY date",
            (since.isoformat(),),
        ).fetchall()
    else:
        filas = conn.execute(
            "SELECT date, distance_km, duration_s, session_type, rpe, pain_flag, pain_note, notes "
            "FROM activities ORDER BY date"
        ).fetchall()

    return [
        Activity(
            date=date.fromisoformat(fecha),
            distance_km=distancia,
            duration_s=duracion,
            session_type=SessionType(tipo),
            rpe=rpe,
            pain_flag=bool(dolor),
            pain_note=nota_dolor,
            notes=notas,
        )
        for fecha, distancia, duracion, tipo, rpe, dolor, nota_dolor, notas in filas
    ]
