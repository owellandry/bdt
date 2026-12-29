# BDT · Simulador de SOL/USDC

[**bdt.py**](bdt.py) es el único script del proyecto. Calcula propuestas, simula operaciones con saldo ficticio y guarda el seguimiento en SQLite. Solo consulta datos públicos de Binance Spot. No pide claves ni envía órdenes.

Usa Python 3.11 o 3.12 desde la raíz del repositorio. Para la consulta y el seguimiento basta la biblioteca estándar.

```powershell
python bdt.py --precio 59.81
python bdt.py
python bdt.py --seguir --minutos 1
```

El primer comando prueba un precio sin conexión. El segundo consulta el mejor precio de venta disponible. El tercero observa el siguiente minuto completo y guarda el resultado. La primera observación puede tardar hasta dos minutos más la demora de la consulta.

**Con el saldo predeterminado de 5 USDC, la estrategia no puede abrir una posición.** Por ejemplo, a 59,81 USDC por SOL, comprar 0,083 SOL cuesta 4,96423 USDC, por debajo del mínimo. El siguiente paso cuesta 5,02404 USDC y supera el saldo. Incluso cuando la compra suma exactamente 5 USDC, la comisión y el redondeo dejan un lote insuficiente para la salida de referencia.

## Seguir una cuenta

```powershell
python bdt.py --seguir --saldo 10 --cuenta prueba.sqlite
```

- El saldo inicial admite entre 0,01 y 50 USDC ficticios, con punto decimal. Cada archivo conserva su propio saldo inicial, posición, residuos, pausas y observaciones.
- Para detener el seguimiento usa Ctrl+C. Para reanudarlo, repite el comando con el mismo saldo inicial y archivo. Los minutos sin conexión se omiten.
- Sin `--cuenta`, BDT crea `papel.sqlite` junto al script o reutiliza una cuenta existente en esa ruta, `papel_v6.sqlite` o `sol_grid/papel_v6.sqlite`. Si encuentra varias, pide que elijas una con `--cuenta`. Las cuentas de otras estrategias tienen un formato distinto.
- El programa verifica los filtros del par al iniciar y cada hora. Las propuestas se evalúan al cierre de cada minuto. Para consultar todas las opciones ejecuta `python bdt.py --help`.

## Reproducir el histórico

Desde una copia nueva, instala las dependencias del histórico y prepara los datos una vez. Reserva alrededor de 1 GB de espacio libre.

```powershell
python -m pip install -r requirements.txt
python bdt.py --descargar
python bdt.py --historico
python bdt.py --historico --saldo 10 --salida datos/prueba-10
```

La descarga comprueba tamaños y sumas SHA-256 de los ZIP enumerados en [velas](fuentes/velas.csv) y [operaciones agregadas](fuentes/agregados.csv). El histórico puede ejecutarse sin conexión si ya existen `datos/minutos.npy` y `datos/cruces_2s.npy`. También reconoce el par anterior `sol_grid/minutos.npy` y `sol_grid/datos/cruces_2s.npy`.

Las velas de 2024 y 2025 inicializan los indicadores. Cada prueba empieza sin posiciones el 1 de enero de 2026 y conserva el saldo hasta el 27 de diciembre de 2026, inclusive, en UTC. Cada ejecución escribe `eventos.csv` y `resumen.json` en `datos/historico-<saldo>` o en la carpeta indicada con `--salida`. Repetir la prueba en esa carpeta sustituye ambos archivos. La cuenta de seguimiento queda intacta.

Con 5 USDC se evaluaron 519.840 minutos. Hubo 264.549 propuestas y 33 cruces de compra. Los 33 quedaron por debajo del mínimo de compra. Sin operaciones ejecutadas no se puede evaluar la rentabilidad. Consulta el [resumen de referencia](referencia/resumen.json) y los [33 descartes](referencia/eventos.csv).

## Reglas de la simulación

1. Cada propuesta dura un minuto y usa solo velas cerradas. Se exige volumen en el minuto previo y un cierre igual o inferior al de cuatro horas antes. La distancia al cierre es el máximo entre 1,5 % y tres veces el rango verdadero relativo suavizado. A partir de 10 % se omite la propuesta.
2. Solo puede haber una posición, de hasta 1 SOL. El presupuesto se limita al menor entre la caja y el saldo inicial. Los precios avanzan de 0,01 en 0,01 USDC y las cantidades de 0,001 en 0,001 SOL. Se estima una comisión del 0,10 % sobre el activo recibido por lado. Tanto la compra como su salida de referencia deben alcanzar 5 USDC.
3. Se ignoran los dos primeros segundos de cada minuto y las operaciones agregadas inferiores a 1 SOL. Las entradas y las salidas por objetivo exigen un cruce del lado correspondiente con un margen de 0,03 %.
4. La meta neta es del 1,2 %. A partir de 90 minutos se intenta vender con la primera venta agresora apta, incluso con pérdida. Si falta volumen o el importe es insuficiente, la posición sigue abierta. Tras una ganancia se esperan 30 minutos y tras una pérdida o empate, 240.
5. Se conservan los residuos de SOL. El patrimonio estimado excluye fracciones inferiores al paso y descuenta costes de salida. El modelo no reconstruye la prioridad de las órdenes en el libro ni garantiza que una posición pueda venderse.

## Próximos cambios

Edita siempre [bdt.py](bdt.py). El seguimiento y el histórico comparten `ofertas`, `presupuesto` y `Cuenta.minuto`. Los prototipos y los informes antiguos siguen disponibles en el [historial de Git](https://github.com/owellandry/bdt/tree/8beb0a4f3a1f802e25c8a62c35387704897ee22c).

Para comprobar los cálculos, las salidas y la persistencia sin conexión, ejecuta las [pruebas](pruebas.md) desde la raíz.

```powershell
python -m doctest -v pruebas.md
```
