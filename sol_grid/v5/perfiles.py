"""Configuraciones congeladas. La búsqueda no actualiza una cuenta abierta."""

from .motor import Regla

PERFILES = {
    # Descenso en 4h, distancia mínima, multiplicador de rango, meta neta, minutos.
    "amplia": Regla(0.02, 0.015, 3.0, 0.012, 4320),
    "breve": Regla(0.02, 0.015, 3.0, 0.018, 240),
    "selectiva": Regla(0.02, 0.020, 3.0, 0.006, 240),
    "activa": Regla(0.0, 0.015, 3.0, 0.012, 90),
}
PERFILES["sin_plazo"] = PERFILES["activa"]._replace(minutos=0)
