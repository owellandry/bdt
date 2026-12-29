"""Panel local autocontenido. Lee los ficheros del informe reproducible."""

import csv
import json

from grid import ROOT


def table(name):
    with (ROOT / name).open(encoding="utf8") as f:
        return list(csv.DictReader(f))


def main():
    data = {}
    summary = table("resultados.csv")
    for name in ["control", "continuo", "ajuste"]:
        data[name] = {
            "d": [
                [
                    r["utc"][:10],
                    round(float(r["patrimonio"]), 3),
                    float(r["sol_usdc"]),
                    int(float(r["abiertas"])),
                ]
                for r in table(name + "/diario.csv")
            ],
            "m": table(name + "/mensual.csv"),
            "p": table(name + "/abiertas.csv"),
            "stats": [x for x in summary if x["periodo"] == name],
        }
    template = (ROOT / "plantilla.html").read_text(encoding="utf-8-sig")
    (ROOT / "panel.html").write_text(
        template.replace("__DATOS__", json.dumps(data, separators=(",", ":"))),
        encoding="utf8",
    )


if __name__ == "__main__":
    main()
