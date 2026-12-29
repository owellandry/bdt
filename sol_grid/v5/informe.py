"""Análisis histórico. Se mide patrimonio, no solo operaciones realizadas."""

from datetime import datetime, timezone
from itertools import product
import numpy as np

from grid import engine
from .laboratorio import OUT, guardar, dd, VACIO
from .mercado import ROOT, DATA, T0, CUT, ANT, NANT, validar
from .motor import simular, INICIAL, COMISION, MARGEN
from .perfiles import PERFILES
from .papel import inicial, leer


def utc(sec):
    return datetime.fromtimestamp(int(sec), timezone.utc).strftime("%Y-%m-%d %H:%M")


def original(a):
    # Mismas reglas y ejecuciones V4. Reconstrucción del patrimonio por minuto.
    d, _, _, pos, ventas, _ = engine(a, 0.015, 0.003, 0.006, 3, record=True)
    filas = []
    cambios = np.zeros((len(a), 3))
    for t, u, p, x, q, neto, caja, *rest in ventas:
        i, j = int((t - T0) / 60), int((u - T0) / 60)
        coste = p * q * (1 + COMISION)
        cambios[i] += (-coste, q, coste)
        cambios[j] += (neto + coste, -q, -coste)
        filas.append([i, j, p, x, q, coste, neto, 0, caja, x])
    for p, q, coste, x, i in pos:
        if q > 0:
            cambios[int(i)] += (-coste, q, coste)
            latente = q * a[-1, 4] * (1 - MARGEN) * (1 - COMISION) - coste
            filas.append([i, -1, p, 0, q, coste, latente, 2, d[-1, 2], x])
    cash, qty, exposicion = np.cumsum(cambios, axis=0).T
    cash += INICIAL
    marks = cash + qty * a[:, 4] * (1 - MARGEN) * (1 - COMISION)
    lows = cash + qty * a[:, 3] * (1 - MARGEN) * (1 - COMISION)
    # Si la venta sucedió después del mínimo, el lote pudo seguir abierto.
    edades = np.zeros(len(a))
    for i, j, p, x, q, coste, neto, motivo, _, _ in filas:
        fin = j if j >= 0 else len(a)
        i = int(i)
        if j >= 0:
            lows[j] += min(
                0, q * a[j, 3] * (1 - MARGEN) * (1 - COMISION) - neto - coste
            )
        np.maximum(edades[i:fin], np.arange(1, fin - i + 1), out=edades[i:fin])
    if not np.allclose(d[:, 1], marks[1439::1440], atol=1e-6, rtol=0):
        raise ArithmeticError("No coincide la contabilidad original")
    return np.column_stack([marks, lows, exposicion, edades]), np.asarray(filas)


def evaluar(name, esc, a, s, l, inicio, periodo, meses):
    saldo = s[inicio - 1, 0] if inicio else INICIAL
    sub = s[inicio:]
    fin = sub[-1, 0]
    compras = l[l[:, 0] >= inicio]
    ganadas = (compras[:, 6] > 0) & (compras[:, 1] >= 0)
    ventas = l[l[:, 1] >= inicio]
    neto = ventas[:, 6].sum()
    # Variación de la plusvalía pendiente, incluido el inventario recibido.
    latente = fin - saldo - neto
    cierres = sub[1439::1440, 0]
    dias = np.diff(np.r_[saldo, cierres]) / np.r_[saldo, cierres[:-1]]
    indices = np.arange(inicio + 1439, len(a), 1440)
    marcadores = {utc(a[i, 0])[:7]: i for i in indices}
    prev = saldo
    positivos = 0
    for mes, i in marcadores.items():
        valor = s[i, 0]
        positivos += int(valor > prev + 1.0e-7)
        meses.append(
            dict(
                perfil=name,
                escenario=esc,
                tramo=periodo,
                mes=mes,
                patrimonio=valor,
                cambio_usdc=valor - prev,
                retorno_pct=100 * (valor / prev - 1),
                exposicion=s[i, 2],
            )
        )
        prev = valor
    plus = ventas[ventas[:, 6] > 0, 6].sum() + max(0, latente)
    minus = -ventas[ventas[:, 6] < 0, 6].sum() + max(0, -latente)
    dias_coste = 0
    for i, j, _, _, _, cost, *_ in l:
        limite = j if j != -1 else len(a)
        dias_coste += max(0, limite - max(inicio, i + 7 * 1440)) * cost / 1440
    return dict(
        perfil=name,
        escenario=esc,
        tramo=periodo,
        inicio_usdc=saldo,
        final_usdc=fin,
        cambio_usdc=fin - saldo,
        retorno_pct=100 * (fin / saldo - 1),
        dd_intravela_pct=dd(sub, saldo),
        dd_cierres_pct=100
        * (1 - min(sub[:, 0] / np.maximum.accumulate(np.maximum(saldo, sub[:, 0])))),
        compras=len(compras),
        ganadoras=int(ganadas.sum()),
        positivo_24h=int(sum(ganadas & (compras[:, 1] - compras[:, 0] <= 1440))),
        ventas=len(ventas),
        ventas_perdida=int(sum(ventas[:, 6] < 0)),
        ventas_por_plazo=int(sum(ventas[:, 7] == 1)),
        pendientes=int(sum(l[:, 1] < 0)),
        realizado_usdc=neto,
        variacion_latente_usdc=latente,
        minutos_max=int(max(sub[:, 3])),
        usdc_dias_mas_de_7d=dias_coste,
        meses_positivos=positivos,
        meses=len(marcadores),
        meses_sin_cambio=sum(
            abs(m["cambio_usdc"]) < 1e-7 for m in meses[-len(marcadores) :]
        ),
        sharpe_diario_anualizado=np.mean(dias) / np.std(dias, ddof=1) * np.sqrt(365)
        if np.std(dias) > 1e-12
        else "",
        factor_con_latente=plus / minus if minus > 1e-7 else "",
    )


def detalle(name, esc, a, l):
    for i, j, p, px, q, cost, neto, motivo, caja, lim in l:
        yield dict(
            perfil=name,
            escenario=esc,
            entrada=utc(a[int(i), 0]),
            salida=utc(a[int(j), 0]) if j >= 0 else "",
            minutos=int((j if j >= 0 else len(a)) - i),
            precio=p,
            sol=q,
            coste=cost,
            objetivo=lim,
            precio_salida=px if j >= 0 else "",
            neto_o_marca=neto,
            motivo=("objetivo", "plazo", "pendiente")[int(motivo)],
            efectivo=caja,
        )


def migracion(a, cruces):
    # Fotografía real del simulador V4 hasta el 31/12/25. No se usa el cierre de 2026.
    estado = inicial("activa", ROOT / "ajuste")
    (lote,) = estado["abiertas"]
    saldo = float(leer(ROOT / "ajuste", "diario.csv")[-1]["patrimonio"])
    if estado["ultimo_ms"] + 1 != a[CUT, 0] * 1000:
        raise ValueError("Periodo V4 equivocado")
    h = np.array(
        [
            saldo,
            estado["efectivo"],
            lote["entrada"] - T0 // 60,
            lote["precio"],
            lote["q"],
            lote["coste"],
            lote["meta"],
        ]
    )
    resumen, operaciones, meses, stress = [], [], [], []
    for nombre in ("activa", "selectiva", "sin_plazo"):
        regla = PERFILES[nombre]
        for secs, lag, margen, fee in product(
            (2, 10), (1, 2, 3, 5), (0.0003, 0.001, 0.002), (0.001, 0.0015)
        ):
            if nombre == "sin_plazo" and (secs, lag, margen, fee) != (
                2,
                1,
                MARGEN,
                COMISION,
            ):
                continue
            s, l = simular(a, regla, margen, lag, fee, cruces[secs], CUT, h)
            final = s[-1, 0]
            if not np.isclose(
                final,
                estado["efectivo"] + lote["coste"] + l[:, 6].sum(),
                rtol=0,
                atol=0.000001,
            ):
                raise ArithmeticError("Descuadre al migrar")
            stress.append(
                dict(
                    perfil=nombre,
                    espera_s=secs,
                    vela=lag,
                    margen=margen,
                    comision=fee,
                    cambio_usdc=final - saldo,
                    patrimonio=final,
                    retorno_pct=100 * (final / saldo - 1),
                )
            )
            if (secs, lag, margen, fee) == (2, 1, MARGEN, COMISION):
                rr = evaluar(nombre, "migracion", a, s, l, CUT, "2026", meses)
                rr["factor_con_latente"] = ""
                rr["minutos_max"] = int(max(s[CUT:, 3].max(), CUT - h[2]))
                rr["espera_max_nuevas"] = int(
                    max(
                        ((j if j >= 0 else len(a)) - i for i, j, *_ in l if i >= CUT),
                        default=0,
                    )
                )
                rr["saldo_tras_heredada"] = l[0, 8] if l[0, 1] >= 0 else ""
                resumen.append(rr)
                operaciones.extend(detalle(nombre, "migracion", a, l))
    guardar(OUT / "migracion.csv", resumen)
    guardar(OUT / "migracion_operaciones.csv", operaciones)
    guardar(OUT / "migracion_mensual.csv", meses)
    guardar(OUT / "migracion_sensibilidad.csv", stress)


def informe():
    OUT.mkdir(exist_ok=True)
    a = np.load(ROOT / "minutos.npy", mmap_mode="r")
    validar(a)
    old = np.load(DATA / "anterior.npy", mmap_mode="r")
    validar(old, NANT, ANT)
    cruces = {n: np.load(DATA / f"cruces_{n}s.npy") for n in (2, 10)}
    migracion(a, cruces)
    prev = np.load(DATA / "anterior_2s.npy")
    resumen, operaciones, meses, estres = [], [], [], []
    s, l = original(a)
    for periodo, inicio in [("continuo", 0), ("2026", CUT)]:
        resumen.append(evaluar("V4", "velas", a, s, l, inicio, periodo, meses))
    for name, r in PERFILES.items():
        for escenario, x, margen, delay in [
            ("velas", VACIO, MARGEN, 1),
            ("cruces", cruces[2], MARGEN, 1),
            ("demora", cruces[2], 0.001, 2),
        ]:
            s, l = simular(a, r, margen, delay, COMISION, x, CUT)
            if not np.isclose(s[-1, 0], INICIAL + l[:, 6].sum(), atol=1e-6, rtol=0):
                raise ArithmeticError("Diferencia de caja")
            for periodo, inicio in [("continuo", 0), ("2026", CUT)]:
                resumen.append(
                    evaluar(name, escenario, a, s, l, inicio, periodo, meses)
                )
            operaciones.extend(detalle(name, escenario, a, l))
        for escenario, margen, delay in [("cruces", MARGEN, 1), ("demora", 0.001, 2)]:
            s, l = simular(old, r, margen, delay, COMISION, prev, 0)
            resumen.append(evaluar(name, escenario, old, s, l, 0, "2021-22", meses))
            operaciones.extend(detalle(name, escenario, old, l))
        if name in ("activa", "selectiva"):
            for secs, lag, margen, fee in product(
                (2, 10), (1, 2, 3, 5), (0.0003, 0.001, 0.002), (0.001, 0.0015)
            ):
                s, l = simular(a, r, margen, lag, fee, cruces[secs], CUT)
                tramo = l[l[:, 0] >= CUT]
                estres.append(
                    dict(
                        perfil=name,
                        espera_s=secs,
                        vela=lag,
                        margen=margen,
                        comision=fee,
                        inicio_2026=s[CUT - 1, 0],
                        fin=s[-1, 0],
                        cambio_usdc=s[-1, 0] - s[CUT - 1, 0],
                        retorno_2026_pct=100 * (s[-1, 0] / s[CUT - 1, 0] - 1),
                        dd_2026_pct=dd(s[CUT:], s[CUT - 1, 0]),
                        compras=len(tramo),
                        ganadoras=int(sum((tramo[:, 6] > 0) & (tramo[:, 1] >= 0))),
                        max_min=int(max(s[CUT:, 3])),
                    )
                )
    for archivo, rows in [
        ("resumen", resumen),
        ("operaciones", operaciones),
        ("mensual", meses),
        ("sensibilidad", estres),
    ]:
        guardar(OUT / (archivo + ".csv"), rows)
    for r in resumen:
        if r["tramo"] == "2026" and (r["escenario"] == "cruces" or r["perfil"] == "V4"):
            print(
                r["perfil"],
                round(r["cambio_usdc"], 4),
                "USDC",
                r["ganadoras"],
                "de",
                r["compras"],
                "positivas, espera máxima",
                r["minutos_max"],
                "min",
            )


if __name__ == "__main__":
    informe()
