# V6 · SOL/USDC con 5 USDC ficticios

**La cuenta terminó con 5 USDC en efectivo y 0 SOL.** Entre el 1 de enero y el 27 de diciembre de 2026 UTC, la estrategia no pudo realizar ninguna compra. Sin operaciones, no se puede medir su rentabilidad ni su tasa de aciertos.

| Qué se midió | Minutos |
|---|---:|
| Histórico completo | 519.840 |
| La estrategia calculó un precio límite | 264.549 |
| La compra cabía en el saldo y alcanzaba el mínimo | 95 |
| También se podía vender el SOL recibido al precio de referencia con el margen simulado | 0 |
| El mercado cruzó el límite con el volumen y el margen requeridos, antes de comprobar el saldo | 33 |

Los 33 cruces ocurrieron fuera de esos 95 minutos. En los 33 casos, al ajustar la cantidad a múltiplos de 0,001 SOL, la compra quedó por debajo de 5 USDC. El simulador registró esos descartes localmente. No se enviaron órdenes. [Ver cada cruce](resultados/eventos.csv) · [Ver el resumen](resultados/resumen.json).

## Cómo interpretar el mínimo

Por ejemplo, a 59,81 USDC por SOL, comprar 0,083 SOL cuesta 4,96423 USDC. El siguiente paso, 0,084 SOL, cuesta 5,02404 USDC. Aunque la cuenta tenga exactamente el mínimo, ninguna de esas cantidades sirve.

Incluso si la compra suma exactamente 5 USDC, una comisión descontada del SOL recibido deja menos de 5 USDC vendibles al mismo precio. La V6 descarta la entrada si no podría revender el lote tras descontar la comisión, redondear y aplicar un margen adverso del 0,03 %. Con estos supuestos y 5 USDC exactos, esta protección siempre impide abrir una posición. Una espera más larga no resuelve ese límite.

- `min_compra_usdc` indica el coste de la cantidad más pequeña que alcanza el mínimo al precio límite.
- `min_con_salida_usdc` estima el coste de un lote que también admite la salida de referencia. Una bajada posterior puede volver a dejar el lote por debajo del mínimo.
- El modelo aplica a todo el histórico los [filtros](https://developers.binance.com/docs/binance-spot-api-docs/filters) de [SOLUSDC](https://data-api.binance.vision/api/v3/exchangeInfo?symbol=SOLUSDC) consultados para la prueba. Usa precios en pasos de 0,01 USDC y cantidades en pasos de 0,001 SOL. Estima una [comisión](https://github.com/binance/binance-spot-api-docs/blob/master/faqs/commission_faq.md) del 0,10 % del activo recibido por lado, sin descuentos. Las condiciones de una cuenta real pueden variar.

## Probar con el mercado en vivo

Desde `sol_grid`, usa el [entorno de V5](../v5/README.md#arranque-rápido-en-windows) con Python 3.11 o 3.12. La consulta y el seguimiento solo leen datos públicos. No necesitan claves ni la descarga histórica.

```bash
python -m pip install -r v5/requirements.txt
python -m v6 --saldo 5
python -m v6 --saldo 5 --seguir --minutos 1
```

La primera consulta usa el mejor precio de venta disponible para mostrar el redondeo. El seguimiento evalúa la estrategia al cerrar cada minuto completo, por lo que la primera observación puede tardar hasta dos minutos más la demora de consulta. Omite `--minutos 1` para seguir hasta pulsar Ctrl+C. La consola debe permanecer abierta.

El seguimiento guarda la caja, SOL, posiciones, pausas y observaciones en `papel_v6.sqlite`. Reanuda con el mismo comando y archivo. No se simulan ejecuciones durante desconexiones. El proceso verifica los filtros al inicio y cada hora. Si cambian, revisa los parámetros antes de continuar. La cuenta de V5 se conserva por separado.

## Repetir el histórico

Si ya tienes las velas y cruces de V5 con dos segundos de espera, basta con el último comando. El histórico crea una simulación independiente y no modifica la cuenta de seguimiento.

```bash
python -m v5.mercado
python -m v5.mercado --agregados
python -m v6 --saldo 5 --historico --salida datos/prueba-v6
```

Las velas de 2024 y 2025 inicializan los indicadores. La cuenta empieza en enero de 2026 sin posiciones y conserva su saldo entre meses. La V6 comparte la señal del [perfil activo de V5](../v5/README.md#qué-hace-la-estrategia). Solo permite una posición de hasta 1 SOL, sin reserva fija y sin aumentar el presupuesto inicial. Conserva los restos de SOL y excluye del patrimonio estimado las fracciones inferiores al paso. Una posición abierta se valora con descuento de costes, aunque pueda estar temporalmente por debajo del mínimo de venta.

Cada propuesta dura un minuto. Se omiten los dos primeros segundos y se exige una operación agregada de al menos 1 SOL que cruce el límite por un 0,03 %. La meta neta es del 1,2 %. A partir de 90 minutos se intenta salir incluso con pérdida si el volumen y el importe lo permiten. El plazo no garantiza la venta. El histórico aproxima las ejecuciones sin conocer la posición de la orden en el libro.
