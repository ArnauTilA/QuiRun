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

# Fase de calibración — SPEC.md sección 7.
# Semanas 2-4: introducir una sesión corta y más rápida que el rodaje fácil,
# para poblar las bandas de duración cortas del estimador de Critical Speed
# (sin variedad de ritmo, la regresión solo mide el ritmo fácil, no la CS real).
# El rodaje fácil + la tirada larga ya cubren de forma natural la banda
# 25-45min; estas distancias buscan cubrir además las bandas 5-12min y
# 12-25min (qué banda cae en cuál depende del ritmo real del usuario ese
# día, no es determinista: por eso se varía la distancia semana a semana).
# 🔴 heurística: distancias fijas conservadoras, no calculadas sobre CS
# (todavía no existe en calibración).
CALIBRATION_VARIETY_KM: dict[int, float] = {2: 2.0, 3: 3.5, 4: 2.5}
