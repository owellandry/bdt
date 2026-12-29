"""Simulador de lotes pequeños. Precios en céntimos, cantidad en milésimas de SOL.

La caja y las fracciones de SOL se guardan en unidades de 10^-8. Comisión
estimada de 1/1000 en el activo recibido. No hay órdenes ni claves de cuenta.
"""

from dataclasses import dataclass
from decimal import Decimal

from v5.perfiles import PERFILES

ACTIVA = PERFILES["activa"]
U = 100_000_000
PASO = 100_000  # 0,001 SOL
MINIMO = 5 * U
MAX_LOTE = 1000  # 1 SOL
MARGEN = 3  # puntos básicos
META = round(ACTIVA.beneficio * 10000)


def centimos(valor):
    n = Decimal(str(valor)) * 100
    if not n.is_finite() or n <= 0 or n != int(n):
        raise ValueError("Se requiere un precio positivo en múltiplos de 0,01")
    return int(n)


def techo(n, d):
    return (n + d - 1) // d


def salida(p):
    return p * (10000 - MARGEN) // 10000


def bruto(p, pasos):
    return p * pasos * 1000


def neto(p, pasos):
    return p * pasos * 999


def recibidos(pasos):
    return pasos * (PASO - PASO // 1000)


def presupuesto(precio, caja):
    """Calcula el mínimo para comprar y poder salir al precio de referencia.

    No cuenta residuos anteriores como garantía de salida de la nueva compra.
    """
    if precio <= 1:
        raise ValueError("Precio insuficiente para modelar una salida")
    compra = techo(MINIMO, bruto(precio, 1))
    venta = techo(MINIMO, bruto(salida(precio), 1))
    seguro = max(compra, techo(venta * 1000, 999))
    cantidad = min(MAX_LOTE, caja // bruto(precio, 1))
    if cantidad < compra:
        motivo = "minimo_compra"
    elif cantidad < seguro:
        motivo = "minimo_salida"
    else:
        motivo = "admisible"
    return {
        "limite": precio / 100,
        "sol_bruto": cantidad / 1000,
        "importe_usdc": bruto(precio, cantidad) / U,
        "min_compra_usdc": bruto(precio, compra) / U,
        "min_con_salida_usdc": bruto(precio, seguro) / U,
        "motivo": motivo,
    }


@dataclass
class Cuenta:
    inicial: int = MINIMO
    caja: int = MINIMO
    sol: int = 0
    coste: int = 0
    entrada: int = -1
    meta: int = 0
    desde: int = 0
    compras: int = 0
    ventas: int = 0
    ganadoras: int = 0
    bloqueos_salida: int = 0
    max_minutos: int = 0
    ultimo: int = -1

    def disponible(self):
        return min(self.inicial, self.caja)

    def resumen(self, precio):
        return {
            "inicial_usdc": self.inicial / U,
            "efectivo_usdc": self.caja / U,
            "sol": self.sol / U,
            "residuo_sol": self.sol % PASO / U,
            "patrimonio_estimado_usdc": round(
                (self.caja + neto(salida(precio), self.sol // PASO)) / U, 8
            ),
            "compras": self.compras,
            "ventas": self.ventas,
            "ganadoras": self.ganadoras,
            "abiertas": int(self.coste > 0),
            "max_minutos": self.max_minutos,
            "intentos_bajo_minimo": self.bloqueos_salida,
        }

    def minuto(self, t, bid, vendido, comprado, primero):
        """Solo precios agregados elegibles, 0 indica que no hubo contrapartida."""
        if t <= self.ultimo:
            raise ValueError("Minuto ya contabilizado")
        self.ultimo = t
        if self.coste:
            edad = t - self.entrada
            self.max_minutos = max(self.max_minutos, edad)
            vence = edad >= ACTIVA.minutos
            if vence:
                if not primero:
                    return None
                px = salida(primero)
            elif comprado * 10000 >= self.meta * (10000 + MARGEN):
                px = self.meta
            else:
                return None
            pasos = self.sol // PASO
            if bruto(px, pasos) < MINIMO:
                self.bloqueos_salida += 1
                return {"motivo": "venta_bajo_minimo", "precio": px / 100}
            cobro = neto(px, pasos)
            beneficio = cobro - self.coste
            self.caja += cobro
            self.sol -= pasos * PASO
            self.coste = 0
            self.desde = t + (30 if beneficio > 0 else 240)
            self.ventas += 1
            self.ganadoras += int(beneficio > 0)
            return {
                "motivo": "plazo" if vence else "objetivo",
                "precio": px / 100,
                "neto_usdc": beneficio / U,
                "minutos": edad,
            }

        if (
            t < self.desde
            or not bid
            or not vendido
            or vendido * 10000 > bid * (10000 - MARGEN)
        ):
            return None
        fondos = self.disponible()
        dato = presupuesto(bid, fondos)
        if dato["motivo"] != "admisible":
            return dato
        pasos = min(MAX_LOTE, fondos // bruto(bid, 1))
        self.coste = bruto(bid, pasos)
        self.caja -= self.coste
        self.sol += recibidos(pasos)
        self.entrada = t
        self.compras += 1
        # Objetivo conservador sin financiar la meta con residuos anteriores.
        vendible = recibidos(pasos) // PASO
        self.meta = techo(self.coste * (10000 + META), 10000 * neto(1, vendible))
        return dict(dato, motivo="compra", meta=self.meta / 100)
