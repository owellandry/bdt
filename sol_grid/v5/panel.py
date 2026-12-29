"""Crea un informe autocontenido a partir de los CSV de la última simulación."""

import csv
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "resultados"


def leer(nombre):
    with (OUT / (nombre + ".csv")).open(encoding="utf8", newline="") as f:
        return list(csv.DictReader(f))


def render():
    base = next(
        x for x in leer("resumen") if x["perfil"] == "V4" and x["tramo"] == "2026"
    )
    datos = {
        "resumen": [base, *leer("migracion")],
        "meses": [
            x for x in leer("mensual") if x["perfil"] == "V4" and x["tramo"] == "2026"
        ]
        + leer("migracion_mensual"),
        "estres": leer("migracion_sensibilidad"),
        "operaciones": leer("migracion_operaciones"),
    }
    plantilla = (HERE / "plantilla.html").read_text(encoding="utf8")
    contenido = json.dumps(datos, ensure_ascii=False).replace("<", "\\u003c")
    (HERE / "informe.html").write_text(
        plantilla.replace("/*DATOS*/", contenido), encoding="utf8"
    )


if __name__ == "__main__":
    render()
