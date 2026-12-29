# SOL/USDC · rejilla con confirmación de rebote

**[V6 con 5 USDC ficticios](v6/README.md)** · [Resumen de 2026](v6/resultados/resumen.json) · [Detalle de los 33 cruces](v6/resultados/eventos.csv). Usa una cuenta separada de V5.

**V5 de papel.** [Comparación sin reiniciar la cuenta](v5/informe.html) · [Instalación, perfiles y continuidad de V4](v5/README.md). El resto de esta página describe la referencia V4.

Abre [el panel histórico](./panel.html) en el navegador. Todo funciona con dinero ficticio. El programa solo lee datos públicos y archivos locales. No incluye firma de órdenes ni conexión a una cuenta de trading. El saldo y los rendimientos se expresan en USDC. No se simulan impuestos, intereses del efectivo ni cambios del valor de USDC frente a otras monedas.

## Lectura de resultados

| Cuenta con lotes de 50 USDC | Patrimonio final | Retorno | Caída máxima | Ventas | Abiertas |
| --- | ---: | ---: | ---: | ---: | ---: |
| Ajuste 2024–2025 | 1.184,50 | +18,45 % | 6,80 % | 639 | 1 |
| Prueba desde cero en 2026 | 1.040,38 | +4,04 % | 7,78 % | 157 | 2 |
| Prueba de 2026 con estrés | 1.001,34 | +0,13 % | 9,12 % | 110 | 2 |
| Sin reiniciar desde enero de 2024 | 1.156,43 | +15,64 % | 8,87 % | 734 | 4 |

El último día es el 27 de diciembre de 2026 UTC. El retorno continuo es acumulado. Entre el cierre de 2025 y el último día, la cuenta continua pasó de 1.184,50 a 1.156,43 USDC (−2,37 %). Su compra más antigua sin vender llevaba más de 409 días abierta. Al cambiar el arranque al primer día de cada mes entre enero de 2024 y enero de 2026, solo dos de esas 25 cuentas ganaron durante el tramo de 2026. El año de inicio y las posiciones heredadas importan.

En la prueba independiente de 2026, el neto realizado ascendió a 47,54 USDC. Las dos posiciones abiertas restaron 7,15 USDC al valorar la salida, con 947,56 USDC de efectivo. La mediana de las ventas fue 40 minutos. Una venta tardó más de 230 días. No hubo ventas en mayo ni julio. La cuenta de lotes de 25 USDC es una comparación posterior a la prueba reservada, con los mismos parámetros y exposición máxima reducida a la mitad.

- [Resultados de todos los escenarios](./resultados.csv). Los campos terminados en pct son porcentajes.
- [Ventas](./control/ventas.csv), [abiertas](./control/abiertas.csv) y [serie diaria](./control/diario.csv) de la prueba independiente.
- [Inventario arrastrado](./arrastre.csv) y [lotes al final del periodo continuo](./continuo/abiertas.csv).
- [Puntos de partida](./ventanas.csv). En 31 de las 39 ventanas de 90 días y en 25 de las 26 de 180 días hubo beneficio bajo los supuestos normales. Se iniciaron cada siete días, por lo que se solapan y no son observaciones independientes.
- [Sensibilidad](./sensibilidad.csv). De 24 combinaciones de demora y margen, 18 terminaron en positivo. No se infiere una probabilidad de beneficio.

## Ejecutar en esta máquina

Desde PowerShell, en la carpeta sol_grid, el entorno local ya está preparado. La actualización sin duración recupera las velas cerradas desde la última ejecución. Para hacer seguimiento durante 60 minutos con lotes de 25 USDC usa el segundo comando.

    .\.venv\Scripts\python.exe papel.py
    .\.venv\Scripts\python.exe papel.py --lote 25 --minutos 60

Cada cuenta empieza con 1.000 USDC, utiliza 48 horas de datos previos para los indicadores y espera una señal posterior. Las carpetas papel y papel25 son independientes. saldo.json contiene el estado de la cuenta ficticia. cuenta.npy conserva sus velas. Al reanudar se reconstruye el estado y se simulan también los minutos transcurridos en ausencia del programa. Los registros representan una reproducción por velas, no confirmaciones de un exchange. Ejecuta una sola instancia por cuenta. Ctrl+C detiene la consulta. El panel HTML corresponde al análisis histórico.

## Método

El motor simula un único mercado, SOLUSDC al contado en Binance. Se usan 1.572.480 velas consecutivas de un minuto desde el 1 de enero de 2024. datos.py verifica los SHA-256 publicados de 35 archivos mensuales y 27 diarios, orden temporal, valores finitos y límites OHLC. El archivo [fuentes.csv](./fuentes.csv) conserva las URL y sumas de verificación. Se normaliza la marca temporal de milisegundos o microsegundos a segundos UTC.

La rejilla tiene seis niveles de hasta 50 USDC, incluyendo la comisión de compra. Así quedan al menos 700 USDC de reserva mientras no se vendan lotes con pérdidas. Sin lotes, la referencia sube con el máximo de cierre desde el último vaciado. Con inventario, se calcula desde la compra abierta más baja. El cierre debe situarse un 1,5 % por debajo de esa referencia y al menos un 5 % por debajo de la media móvil exponencial de 2.880 minutos. Se exige un rebote del 0,3 % desde el mínimo de cierres registrado bajo el nivel. El filtro y la pausa entre órdenes limitan la frecuencia.

La entrada se modela en la apertura del minuto siguiente con un 0,03 % desfavorable, redondeo de precio a 0,01 y cantidad a 0,001 SOL. Se rechazan precios fuera del intervalo del −2 % al +0,3 % respecto a la señal, compras inferiores al mínimo con margen y volumen insuficiente en la vela anterior. Cada lote tiene un límite independiente que exige 0,6 % de ganancia sobre el coste tras las dos comisiones estimadas del 0,10 %. Solo desde el minuto posterior a la compra se acepta la venta si el máximo cruza el límite por un 0,03 % y hay volumen. Se imputa el precio límite, nunca el máximo. Se permite como máximo un 10 % del volumen de la vela para ventas. El escenario de estrés eleva ambos márgenes al 0,10 % y añade una vela de demora de entrada.

El patrimonio incluye efectivo y SOL a precio de cierre menos margen y comisión de salida. La caída se calcula desde el máximo de patrimonio sobre cierres de un minuto. El cálculo no captura todos los movimientos intraminuto, colas, fallos, órdenes parciales, descuentos, reglas históricas de cada cuenta ni profundidad real. La regla de venta puede inmovilizar indefinidamente el saldo de un lote. No hay apalancamiento, reinversión creciente ni liquidación forzada al final.

## Selección y reproducción

El ajuste inicial exploró 320 configuraciones. La segunda etapa evaluó 384 combinaciones, con solapamiento respecto a la primera. La selección se limitó a 2024, 2025 y la unión de ambos sin reiniciar, bajo dos escenarios de costes. La puntuación de robustez combina el peor y el promedio de los retornos, el peor trimestre de 90 días, el porcentaje de ventanas positivas, la caída máxima y la fracción de tiempo con todos los niveles ocupados. El código exacto está en robustez.py. Exigí retornos positivos en las seis pruebas, caída máxima del 10 %, al menos 30 ventas, menos del 20 % de saturación y ventanas de 90 días positivas medidas cada 30 días. Elegí la mejor puntuación del subconjunto antes de probar 2026. El modelo alternativo obtuvo la mayor puntuación general sin el último requisito. La rejilla simple elimina tanto la confirmación de rebote como el filtro de tendencia. Los archivos de ajuste expresan proporciones en formato decimal.

Para reinstalar en otro equipo usa Python 3.11 con un entorno virtual local e instala requirements.txt. Después ejecuta los siguientes comandos desde sol_grid con el entorno activado. datos.py es necesario para reconstruir minutos.npy si falta. Los demás análisis históricos funcionan sin conexión tras ese paso.

    python datos.py
    python ajustar_grid.py
    python robustez.py
    python informe.py
    python estabilidad.py
    python panel_grid.py
    python -m unittest -q

Documentación de origen

- [Archivos y marcas temporales](https://github.com/binance/binance-public-data)
- [Datos públicos de mercado](https://developers.binance.com/docs/binance-spot-api-docs/rest-api/market-data-endpoints)
- [Tarifas spot de referencia](https://www.binance.com/en/fee/trading)
- [Filtros actuales del par](https://api.binance.com/api/v3/exchangeInfo?symbol=SOLUSDC)
