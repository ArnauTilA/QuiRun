"""Todos los umbrales numéricos de las reglas, en un solo sitio.

Ver CLAUDE.md, sección "Restricciones duras (inviolables)".
"""

# HR-1 — techo de sesión individual
HR1_WINDOW_DAYS = 30
HR1_CAP_RATIO = 1.10
HR1_FALLBACK_CAP_KM = 8.0

# HR-3 — distribución de intensidad
HR3_MIN_EASY_RATIO = 0.75
HR3_MAX_QUALITY_SESSIONS = 2
HR3_MIN_HOURS_BETWEEN_QUALITY = 48

# Límites adicionales
MAX_WEEKLY_KM = 70.0
MAX_RUNNING_DAYS = 5
MIN_REST_DAYS = 2
MAX_LONG_RUN_KM = 32.0

# Duración del plan (caso de uso concreto: maratón, ver CLAUDE.md)
TOTAL_PLAN_WEEKS = 30
