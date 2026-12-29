"""Reglas V5 para SOL/USDC de papel. Precios en USDC, tiempos en minutos UTC."""

import math
from typing import NamedTuple

import numpy as np

try:
    from numba import njit
except ImportError:

    def njit(**kwargs):
        return lambda f: f


INICIAL, LOTE, RESERVA = 1000.0, 50.0, 700.0
COMISION, MARGEN = 0.001, 0.0003
ESPERA = 2


class Regla(NamedTuple):
    caida4h: float
    distancia: float
    rango: float
    beneficio: float
    minutos: int


@njit(cache=True)
def nuevo_rango(anterior, alto, bajo, cierre, previo):
    real = (max(alto, previo) - min(bajo, previo)) / cierre
    return anterior + (real - anterior) * (2.0 / 61.0)


@njit(cache=True)
def precio_limite(cierre, previo4h, rango, regla):
    # Cotización pasiva válida solo un minuto, calculada con velas ya cerradas.
    if cierre > previo4h * (1.0 - regla.caida4h):
        return 0.0
    paso = max(regla.distancia, regla.rango * rango)
    if paso >= 0.10:
        return 0.0
    return math.floor(cierre * (1.0 - paso) * 100.0) / 100.0


@njit(cache=True)
def oferta(cierre, previo4h, rango, regla, efectivo, comision):
    precio = precio_limite(cierre, previo4h, rango, regla)
    if precio <= 0:
        return 0.0, 0.0
    q = min(
        1.0,
        math.floor(min(efectivo - RESERVA, LOTE) / (precio * (1.0 + comision)) * 1000.0)
        / 1000.0,
    )
    if q * precio < 5.01:
        return 0.0, 0.0
    return precio, q


@njit(cache=True)
def objetivo(precio, beneficio, comision):
    return (
        math.ceil(
            precio * (1.0 + comision) * (1.0 + beneficio) / (1.0 - comision) * 100.0
        )
        / 100.0
    )


@njit(cache=True)
def liquidar(px, margen):
    return math.floor(px * (1.0 - margen) * 100.0) / 100.0


@njit(cache=True)
def simular(a, regla, margen, demora, comision, cruces, corte, herencia=None):
    """Cruces opcionales desde corte: mínimo vendido, máximo comprado y primera venta.
    Una posición. Las velas no aportan señal y ejecución a la vez.
    """
    if (
        demora < 1
        or margen < 0
        or margen >= 1
        or not 0 <= comision < 1
        or regla.minutos < 0
    ):
        raise ValueError("Costes, demora o plazo inválidos")
    n = len(a)
    if len(cruces) and len(cruces) != n - corte:
        raise ValueError("Los cruces no cubren la evaluación")
    serie = np.empty(
        (n, 4)
    )  # patrimonio, peor marca intravela estimada, coste vivo, antigüedad
    diario = np.empty(
        (n // 30 + 3, 10)
    )  # índice entrada/salida, precios, SOL, coste, PnL, motivo, saldo, objetivo
    caja = INICIAL
    q = compra = limite = coste = 0.0
    rango = 0.002
    entrada = cerradas = siguiente = 0
    for i in range(n):
        k = i - demora
        if k >= 1:
            rango = nuevo_rango(rango, a[k, 2], a[k, 3], a[k, 4], a[k - 1, 4])
        if herencia is not None and i < corte:
            # Mantener la cotización de V4 al corte y precalentar los indicadores.
            # Los resultados anteriores siguen perteneciendo al motor original.
            serie[i, 0] = herencia[0]
            serie[i, 1] = herencia[0]
            serie[i, 2] = 0.0
            serie[i, 3] = 0.0
            continue
        if herencia is not None and i == corte:
            caja = herencia[1]
            entrada = int(herencia[2])
            compra, q, coste, limite = (
                herencia[3],
                herencia[4],
                herencia[5],
                herencia[6],
            )
        bajo, alto, salida = a[i, 3], a[i, 2], a[i, 1]
        ticks = len(cruces) > 0 and i >= corte
        if ticks:
            bajo, alto, salida = (
                cruces[i - corte, 0],
                cruces[i - corte, 1],
                cruces[i - corte, 2],
            )
        marca = caja + q * liquidar(a[i, 3], margen) * (1.0 - comision)
        if q > 0:
            vence = regla.minutos > 0 and i - entrada >= regla.minutos
            px = 0.0
            if vence:
                if salida > 0 and (ticks or a[i, 5] >= 10 * q):
                    px = liquidar(salida, margen)
            elif alto >= limite * (1.0 + margen) and (ticks or a[i, 5] >= 10 * q):
                px = limite
            if px * q >= 5.0:
                neto = px * q * (1.0 - comision)
                pnl = neto - coste
                caja += neto
                diario[cerradas, :] = np.array(
                    [
                        float(entrada),
                        float(i),
                        compra,
                        px,
                        q,
                        coste,
                        pnl,
                        1.0 if vence else 0.0,
                        caja,
                        limite,
                    ]
                )
                cerradas += 1
                siguiente = i + (240 if pnl <= 0 else 30)
                q = coste = 0.0
        elif i >= siguiente and k >= 240 and a[k, 5] > 0:
            bid, units = oferta(a[k, 4], a[k - 240, 4], rango, regla, caja, comision)
            if (
                units > 0
                and bajo <= bid * (1.0 - margen)
                and (ticks or a[i, 5] >= 10 * units)
            ):
                entrada, compra, q = i, bid, units
                limite = objetivo(compra, regla.beneficio, comision)
                coste = compra * q * (1.0 + comision)
                caja -= coste
                marca = caja + q * liquidar(a[i, 3], margen) * (1.0 - comision)
        valor = caja + q * liquidar(a[i, 4], margen) * (1.0 - comision)
        serie[i, 0] = valor
        serie[i, 1] = min(marca, valor)
        serie[i, 2] = coste
        serie[i, 3] = i - entrada + 1 if q > 0 else 0
    if q > 0:
        diario[cerradas, :] = np.array(
            [
                float(entrada),
                -1.0,
                compra,
                0.0,
                q,
                coste,
                serie[-1, 0] - caja - coste,
                2.0,
                caja,
                limite,
            ]
        )
        cerradas += 1
    return serie, diario[:cerradas].copy()
