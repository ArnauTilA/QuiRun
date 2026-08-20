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

# Progresión de la tirada larga (sustituye al enfoque de Critical Speed).
# 🟡 razonable: rango habitual en planes de maratón amateur, tirada larga
# por debajo de la distancia de carrera completa (gestión de fatiga/lesión).
# Ya está acotado por el propio MAX_LONG_RUN_KM.
TARGET_LONG_RUN_KM = 30.0

# Cada cuántas semanas hay una semana de descarga, y cuánto se reduce.
# 🟡 razonable: práctica común de periodización (build/cutback), no una
# cifra de un estudio específico.
CUTBACK_EVERY_N_WEEKS = 4
CUTBACK_REDUCTION_RATIO = 0.75

# Semanas reservadas al taper al final del plan: no se sigue construyendo
# volumen en ellas. Coincide con Phase.TAPER (semanas 29-30).
TAPER_WEEKS = 2

# HR-1 (Frandsen et al. 2025) es también el límite de velocidad de
# progresión: ninguna subida de tirada larga puede ser más agresiva que
# el propio techo de seguridad de sesión individual.
LONG_RUN_GROWTH_RATIO = HR1_CAP_RATIO
