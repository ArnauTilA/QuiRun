"""Traducción de Critical Speed a ritmos por zona.

Ver SPEC.md sección 3. Todas las zonas se calculan sobre `cs_lower_ms`,
nunca sobre `cs_ms`: aplicación directa de P1 (ante la duda, prescribir menos).
"""

from quirun.models import FitnessEstimate, Zone

# % de cs_lower_ms por zona (extremo lento, extremo rápido)
_ZONE_RATIOS: dict[Zone, tuple[float, float]] = {
    Zone.EASY: (0.70, 0.80),
    Zone.MARATHON: (0.88, 0.88),
    Zone.THRESHOLD: (0.92, 0.97),
    Zone.FAST: (1.05, 1.10),
}


def pace_range_s_per_km(fitness: FitnessEstimate, zone: Zone) -> tuple[float, float]:
    """Rango de ritmo (seg/km) para una zona: (extremo lento, extremo rápido)."""
    ratio_lento, ratio_rapido = _ZONE_RATIOS[zone]
    velocidad_lenta = fitness.cs_lower_ms * ratio_lento
    velocidad_rapida = fitness.cs_lower_ms * ratio_rapido

    ritmo_lento = 1000 / velocidad_lenta if velocidad_lenta > 0 else float("inf")
    ritmo_rapido = 1000 / velocidad_rapida if velocidad_rapida > 0 else float("inf")

    return (ritmo_lento, ritmo_rapido)
