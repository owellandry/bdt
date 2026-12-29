"""Reproducción aislada, con el capital inicial intacto entre meses."""

import csv
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from v5.mercado import CUT, DATA, ROOT, validar
from v5.motor import ESPERA, njit, nuevo_rango, precio_limite

from .motor import ACTIVA, MARGEN, Cuenta, presupuesto


@njit(cache=True)
def ofertas(a):
    limites = np.zeros(len(a), dtype=np.int64)
    rango = 0.002
    for i in range(1, len(a) - 1):
        rango = nuevo_rango(rango, a[i, 2], a[i, 3], a[i, 4], a[i - 1, 4])
        if i >= 240 and a[i, 5] > 0:
            limites[i + 1] = round(
                100 * precio_limite(a[i, 4], a[i - 240, 4], rango, ACTIVA)
            )
    return limites


def ejecutar(capital, carpeta):
    a = np.load(ROOT / "minutos.npy", mmap_mode="r")
    validar(a)
    bids = ofertas(a)[CUT:]
    cruces = np.load(DATA / f"cruces_{ESPERA}s.npy")
    if (
        cruces.shape != (len(bids), 3)
        or np.isnan(cruces).any()
        or (cruces < 0).any()
        or not np.isfinite(cruces[:, 1:]).all()
    ):
        raise ValueError("Faltan datos agregados de 2026")
    px = np.rint(np.where(np.isfinite(cruces), cruces, 0) * 100).astype(np.int64)
    cuenta = Cuenta(capital, capital)
    filas = []
    conteo = Counter()
    for i, bid in enumerate(bids):
        bid = int(bid)
        t = int(a[CUT + i, 0]) // 60
        if not cuenta.coste:
            if not bid or t < cuenta.desde:
                continue
            conteo["minutos_con_propuesta"] += 1
            motivo = presupuesto(bid, cuenta.disponible())["motivo"]
            if motivo != "minimo_compra":
                conteo["minutos_que_cumplen_minimo_compra"] += 1
            if motivo == "admisible":
                conteo["minutos_con_salida_admisible"] += 1
            if not px[i, 0] or px[i, 0] * 10000 > bid * (10000 - MARGEN):
                continue
        evento = cuenta.minuto(t, bid, *map(int, px[i]))
        if evento:
            conteo[evento["motivo"]] += 1
            filas.append(
                dict(
                    utc=datetime.fromtimestamp(t * 60, UTC).strftime("%Y-%m-%d %H:%M"),
                    **evento,
                    efectivo_usdc=cuenta.caja / 1e8,
                )
            )
    resumen = dict(
        inicio_utc="2026-01-01",
        fin_utc="2026-12-27",
        minutos=len(bids),
        **cuenta.resumen(round(100 * a[-1, 4])),
        minutos_con_propuesta=conteo["minutos_con_propuesta"],
        minutos_que_cumplen_minimo_compra=conteo["minutos_que_cumplen_minimo_compra"],
        minutos_con_salida_admisible=conteo["minutos_con_salida_admisible"],
        cruces_de_compra=conteo["minimo_compra"]
        + conteo["minimo_salida"]
        + cuenta.compras,
        rechazadas_por_compra=conteo["minimo_compra"],
        rechazadas_por_salida=conteo["minimo_salida"],
    )
    carpeta = Path(carpeta)
    carpeta.mkdir(exist_ok=True, parents=True)
    with (carpeta / "eventos.csv").open("w", encoding="utf8", newline="") as f:
        columnas = list(
            dict.fromkeys(["utc", "motivo"] + [k for row in filas for k in row])
        )
        w = csv.DictWriter(f, fieldnames=columnas, lineterminator="\n")
        w.writeheader()
        w.writerows(filas)
    (carpeta / "resumen.json").write_text(
        json.dumps(resumen, indent=2) + "\n", encoding="utf8"
    )
    return resumen
