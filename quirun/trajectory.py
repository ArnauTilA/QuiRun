"""Chequeo de viabilidad del objetivo. Ver SPEC.md sección 6 (rediseñada).

No predice ritmo ni marca — sería falsa precisión con los datos que hay
(ver CLAUDE.md: "Predicciones de marca con falsa precisión: siempre
rangos"). Responde una pregunta más simple y más robusta: dado dónde
está tu tirada larga hoy y cuántas semanas quedan, ¿da tiempo a llegar a
una base de resistencia seguridad sin forzar subidas más agresivas de
lo que HR-1 permite?
"""

import math

from quirun.models import TrajectoryCheck
from quirun.rules.constants import LONG_RUN_GROWTH_RATIO, TAPER_WEEKS, TARGET_LONG_RUN_KM

# Cada escalón de subida (al ritmo máximo que permite HR-1) necesita una
# semana de asimilación/descarga detrás: dos semanas por escalón. 🟡
# razonable, práctica común de periodización, no una cifra de un estudio.
_SEMANAS_POR_ESCALON = 2

# Margen bajo el cual se considera "con holgura" en vez de "justo".
_MARGEN_ON_TRACK = 0.7


def check_trajectory(
    current_long_run_km: float,
    weeks_remaining: int,
    target_long_run_km: float = TARGET_LONG_RUN_KM,
) -> TrajectoryCheck:
    if current_long_run_km >= target_long_run_km:
        pasos_necesarios = 0
    else:
        pasos_necesarios = math.ceil(
            math.log(target_long_run_km / max(current_long_run_km, 0.1))
            / math.log(LONG_RUN_GROWTH_RATIO)
        )

    semanas_necesarias_min = pasos_necesarios * _SEMANAS_POR_ESCALON
    semanas_disponibles = weeks_remaining - TAPER_WEEKS

    if semanas_disponibles <= 0 or semanas_necesarias_min > semanas_disponibles:
        status = "unrealistic"
    elif semanas_necesarias_min <= semanas_disponibles * _MARGEN_ON_TRACK:
        status = "on_track"
    else:
        status = "tight"

    if status == "on_track":
        message = (
            f"Con tu tirada larga actual ({current_long_run_km:.1f} km) y "
            f"{weeks_remaining} semanas por delante, hay margen de sobra para "
            f"llegar a los {target_long_run_km:.0f} km de forma gradual."
        )
        alternativa = None
    elif status == "tight":
        message = (
            f"Es alcanzable llegar a los {target_long_run_km:.0f} km, pero sin margen: "
            "necesitas subir la tirada larga de forma consistente casi todas las "
            "semanas que quedan, sin muchos parones grandes."
        )
        alternativa = None
    else:
        semanas_extra = max(semanas_necesarias_min - max(semanas_disponibles, 0), 1)
        message = (
            f"Con {current_long_run_km:.1f} km de tirada larga actual y "
            f"{weeks_remaining} semanas, no da tiempo a llegar de forma segura a "
            f"{target_long_run_km:.0f} km sin forzar subidas más agresivas de lo "
            "que el techo de seguridad (HR-1) permite."
        )
        alternativa = (
            f"Necesitarías unas {semanas_extra:.0f} semanas más, o bajar el objetivo "
            "a 'terminar sano' con una tirada larga máxima más corta."
        )

    return TrajectoryCheck(
        status=status,
        current_long_run_km=round(current_long_run_km, 1),
        target_long_run_km=target_long_run_km,
        weeks_remaining=weeks_remaining,
        weeks_needed_min=semanas_necesarias_min,
        message=message,
        suggested_alternative=alternativa,
    )
