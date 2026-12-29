# Pruebas de BDT

Ejecuta `python -m doctest -v pruebas.md` desde la raíz. Estas pruebas funcionan sin conexión, sin instalar dependencias y sin tocar cuentas locales.

## Importes y límites

Los precios están en céntimos y los saldos internos en unidades de 10⁻⁸. Según el precio, los 5 USDC pueden quedarse cortos para comprar o para volver a vender tras descontar la comisión.

    >>> import bdt
    >>> bdt.presupuesto(5981, 5 * bdt.U)["motivo"]
    'minimo_compra'
    >>> bdt.presupuesto(10000, 5 * bdt.U)["motivo"]
    'minimo_salida'
    >>> bdt.presupuesto(10000, 10 * bdt.U)["motivo"]
    'admisible'
    >>> bdt.presupuesto(1000, 50 * bdt.U)["sol_bruto"]
    1.0

Comprobamos el redondeo y el motivo de descarte en los 33 cruces de referencia. La reproducción de todas las velas se comprueba por separado con `--historico`.

    >>> import csv
    >>> with open("referencia/eventos.csv", encoding="utf-8") as archivo:
    ...     cruces = list(csv.DictReader(archivo))
    >>> len(cruces)
    33
    >>> for fila in cruces:
    ...     plan = bdt.presupuesto(bdt.centimos(fila["limite"]), 5 * bdt.U)
    ...     assert all(str(valor) == fila[clave] for clave, valor in plan.items())

## Señal y ejecución

La vela en curso puede marcar el patrimonio, pero cambiarla no debe alterar el precio de la propuesta.

    >>> velas = [(100, 100, 100, 1)] * 242
    >>> list(bdt.ofertas(velas, 241))
    [9850]
    >>> velas[-1] = (125, 80, 120, 0)
    >>> list(bdt.ofertas(velas, 241))
    [9850]
    >>> velas[-2] = (100, 100, 100, 0)
    >>> list(bdt.ofertas(velas, 241))
    [0]

A 100 USDC, una venta agresora a 99,98 todavía no cruza el margen. A 99,97 sí. La posición solo puede venderse en otro minuto. Al cerrar quedan residuos de SOL y se respeta la pausa.

    >>> capital = 10 * bdt.U
    >>> cuenta = bdt.Cuenta(capital, capital)
    >>> cuenta.minuto(9, 10000, 9998, 0, 9998)[1] is None
    True
    >>> cuenta.minuto(10, 10000, 9997, 11000, 9997)[1]["motivo"]
    'compra'
    >>> cuenta.compras, cuenta.ventas, cuenta.meta
    (1, 0, 10233)
    >>> cuenta.minuto(11, 0, 0, 11000, 0)[1]["motivo"]
    'objetivo'
    >>> cuenta.caja, cuenta.sol, cuenta.desde, cuenta.disponible()
    (1012053933, 90000, 41, 1000000000)
    >>> cuenta.minuto(40, 10000, 9997, 0, 9997)
    (None, None)

Al vencer el plazo hace falta una contrapartida y el importe de venta debe superar el mínimo. Una pérdida activa cuatro horas de pausa.

    >>> cuenta.minuto(41, 10000, 9997, 0, 9997)[1]["motivo"]
    'compra'
    >>> cuenta.minuto(131, 0, 0, 0, 0)
    (None, None)
    >>> cuenta.minuto(132, 0, 4000, 0, 4000)[1]["motivo"]
    'venta_bajo_minimo'
    >>> cuenta.minuto(133, 0, 9000, 0, 9000)[1]["motivo"]
    'plazo'
    >>> cuenta.desde, cuenta.bloqueos_salida, cuenta.ventas
    (373, 1, 2)

## Persistencia

Reabrir una cuenta conserva la posición. Si llega dos veces el mismo minuto, solo se escribe una observación.

    >>> import sqlite3
    >>> db = sqlite3.connect(":memory:")
    >>> inicial = bdt.iniciar_cuenta(db, capital)
    >>> datos = (9997, 0, 9997)
    >>> bdt.registrar(db, capital, 10, 10000, 9997, datos)["abiertas"]
    1
    >>> bdt.registrar(db, capital, 10, 10000, 9997, datos) is None
    True
    >>> bdt.iniciar_cuenta(db, capital).compras
    1
    >>> db.execute("SELECT COUNT(*) FROM minutos").fetchone()
    (1,)
    >>> bdt.iniciar_cuenta(db, 5 * bdt.U)
    Traceback (most recent call last):
        ...
    ValueError: Usa el saldo inicial de esta cuenta o elige otro archivo con --cuenta.
    >>> db.close()
