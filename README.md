# BDT · Simulador de trading

**[V6 · Prueba con 5 USDC ficticios](sol_grid/v6/README.md)**. La simulación registró [33 cruces](sol_grid/v6/resultados/eventos.csv). Ninguno alcanzó el mínimo de compra tras redondear la cantidad de SOL.

La versión actual está en [sol_grid](sol_grid/README.md). Simula una rejilla de SOL/USDC con saldo ficticio y datos de Binance Spot. Consulta los [resultados históricos](sol_grid/resultados.csv) o abre localmente [panel.html](sol_grid/panel.html).

Para reproducir el análisis desde una copia nueva, entra en sol_grid, usa Python 3.11 e instala las dependencias de esa carpeta. Ejecuta python datos.py para descargar y validar las velas antes de lanzar las pruebas. No se necesitan claves de trading.

## Versiones anteriores

La raíz conserva los prototipos de Pump.fun. Las grabaciones locales originales y sus informes no se incluyen en Git. Las pruebas históricas que leen sesion1.gz y sesion2.gz requieren esas capturas específicas.

# Pump.fun · simulador con venta condicionada al beneficio

La versión 3 utiliza SOL ficticio. Opera sobre eventos públicos confirmados, sin firma, claves ni cartera. El panel muestra cuánto queda después de incluir las posiciones pendientes. El filtro de venta garantiza un mínimo únicamente dentro del modelo y solo para operaciones cerradas. Puede dejar bloqueadas todas las plazas durante tiempo indefinido.

## Uso

Desde esta carpeta con Python 3.11, instala las dependencias si faltan. Para repetir el control guardado, no hace falta conexión.

    python -m pip install -r requirements.txt
    python -m unittest
    python bot.py control.jsonl

Para probar en directo durante cinco minutos, usa un nombre nuevo. Abre el archivo panel.html en la carpeta con extensión .v3. Se actualiza aproximadamente cada diez segundos cuando llegan datos. Ctrl+C detiene el experimento y conserva los eventos registrados.

    python bot.py nueva.jsonl --directo 300

También puedes usar un nombre generado automáticamente con la fecha y hora UTC.

    python bot.py --directo 300

Para continuar la misma cuenta, incluye todas las capturas anteriores en orden, sin solapamientos. Solo se escribe en el último archivo, que debe ser nuevo. Un intervalo sin datos puede activar el freno. Si se omiten las capturas anteriores se inicia otra cuenta ficticia.

    python bot.py nueva.jsonl continuacion.jsonl --directo 300

Para comparar los parámetros sobre capturas ya guardadas y reproducir la validación, ejecuta

    python comparar.py
    python comparar.py sesion1.gz sesion2.gz sinvpn.gz desarrollo.jsonl
    python validar.py sesion1.gz sesion2.gz sinvpn.gz desarrollo.jsonl control.jsonl

comparar.py vuelve a crear comparacion_v3.csv. ajuste_inicial.csv conserva la primera comparación. validar.py escribe evaluacion.v3/sensibilidad.csv, con una cuenta por sesión y otra continua que conserva posiciones, freno y saldo. No sustituye las reglas de bot.py. Cada escenario parte de 1 SOL. Se usa como referencia conservar ese SOL. La rentabilidad en dólares puede ser distinta.

## Qué simula el programa

- mercado.py guarda en JSONL únicamente los eventos de las curvas SOL compatibles. directo.py y eventos.py conservan los filtros de la V2. Se usa la última operación de cada token por slot cuando llega otro slot. El último slot incompleto se excluye. Las ventanas usan hora local de recepción y el RPC puede retrasar u omitir datos.
- La regla ajustada exige un retroceso de entre el 6 % y el 20 % desde el máximo de 15 segundos y un rebote mínimo del 0,5 % desde el mínimo de las cuatro últimas operaciones. Exige al menos diez direcciones compradoras con compras de 0,01 SOL, cuatro slots, volumen de 0,5 SOL, 5 SOL de reserva real y limita el peso de una operación al 65 %. Las direcciones no identifican propietarios únicos.
- Tamaño fijo de 0,02 SOL, tres plazas, sin apalancamiento ni compras adicionales para promediar pérdidas. La entrada se descarta si el precio cambia fuera del rango de −8 % a +1,5 % desde la señal. Se modela un gasto de 0,00005 SOL por intento ejecutado o rechazado. Una orden caducada antes de comprobar la ejecución no genera gastos en este modelo.
- El motor usa las reservas virtuales, con comisión de protocolo y creador de al menos 1,25 % por lado. Demora mínima de 1 segundo y deslizamiento del 0,5 % por lado. Estrés con 2 segundos y 1 %. Se comprueba el precio después de la demora. Si ya no queda un 2 % neto sobre el tamaño de la compra para la regla ajustada, la venta se rechaza. Las comisiones de intentos fallidos se incorporan al siguiente objetivo. A partir de cinco fallos se espera un minuto entre reintentos. Se espera 15 segundos tras una venta antes de volver a entrar en el mismo token.
- El freno bloquea nuevas entradas tras una caída de 0,02 SOL desde el máximo del patrimonio. Sigue intentando vender con beneficio. Esta cifra no es un límite de pérdida garantizado. El precio de salida estimado se considera cero después de 15 segundos sin cotización, sin liquidez suficiente o al finalizar la curva. Una posición puede recuperar valor si vuelve a cotizar. No se sigue su migración a PumpSwap.
- El patrimonio suma efectivo y valor neto estimado de salida. El neto cerrado descuenta las entradas rechazadas. El neto abierto incorpora el coste y los intentos fallidos de cada posición pendiente. Se cumple que patrimonio = 1 + neto cerrado + neto abierto. El resultado si se pierde todo lo pendiente es efectivo menos 1. En el registro de acciones, los fallos ya están incluidos en el beneficio de su venta posterior.
- El panel y los CSV se guardan localmente. curva.csv recoge muestras aproximadamente cada segundo, mientras la caída máxima se calcula sobre todas las actualizaciones. Las capturas contienen identificadores públicos de operaciones o direcciones. El archivo de salida puede dejar de actualizarse si otro programa bloquea los CSV.
- El motor no simula prioridad real, creación de cuentas, cambios de tarifa especiales, impacto persistente de órdenes propias ni ejecución confirmada de una transacción. Los resultados son estimaciones de investigación.

## Selección y control

Se exploraron 162 combinaciones. Se pide un mínimo de dos ventas por escenario para la selección. La puntuación es la media de los resultados más la mitad del peor resultado menos la cuarta parte de la mayor caída. La primera selección usó las tres grabaciones anteriores y quedó fija antes de evaluar desarrollo.jsonl. Tras añadir esa captura se seleccionó una segunda candidata de retroceso para validar.py. control.jsonl quedó fuera de ambos ajustes. No se suman los balances de estrategias ni las réplicas con costes distintos como si fueran muestras independientes. Las capturas son demasiado breves para establecer estabilidad.

# Laboratorio en directo · versión 2

Solo simulación. No importa claves ni firma, transmite o financia órdenes. Se conecta al RPC público de Solana por WebSocket y escucha logs confirmados del programa Pump. Usa Python 3.11 y ejecuta desde esta carpeta.

    python -m pip install -r requirements.txt
    python -m unittest
    python laboratorio.py sesion1.gz
    python ajustar.py sesion1.gz
    python laboratorio.py sesion2.gz

Para observar cinco minutos nuevos con las mismas cuatro reglas y sus variantes de estrés, elige un nombre de archivo nuevo.

    python laboratorio.py nueva.gz 300

Sin duración, reproduce un archivo existente. Con duración, crea un archivo comprimido con registros públicos y horas de recepción. Puede ocupar varios MB por minuto. Ctrl+C finaliza el muestreo. El informe se guarda en una carpeta con extensión .informe. Los resúmenes distinguen operaciones cerradas, fondos pendientes y efectivo. Los registros detallados identifican el token por sus 32 bytes en hexadecimal. Las fechas son segundos Unix. El archivo de captura puede contener direcciones públicas de terceros.

## Cómo interpretar los resultados

Cada regla empieza con 1 SOL ficticio, hasta tres posiciones de 0,05 SOL, pausa de 15 segundos por moneda tras salir y freno de nuevas entradas al caer 0,02 SOL desde el máximo realizado. El freno no garantiza ese límite. Las posiciones pendientes se descuentan íntegramente del efectivo y de la caída final, sin contarlas como pérdidas realizadas. Comparación pasiva en SOL, quedarse fuera mantiene 1 SOL.

Se exige actividad en varios slots, compras desde direcciones distintas, reservas reales de al menos 3 SOL y que ninguna operación supere el 75 % del volumen de la ventana. Varias direcciones pueden tener un mismo dueño. La señal ajustada busca una caída del 4 al 20 % en seis segundos con cinco compradores y un repunte. Objetivo neto del 3 %, salida por caída neta del 6 % o tiempo de ocho segundos. Las órdenes esperan otra actualización del mercado en un slot posterior, con un segundo de demora y un 0,5 % de deslizamiento por lado. En estrés son dos segundos y un 1 %. Se aplica la comisión de protocolo y creador con suelo del 1,25 % y se suponen 0,00005 SOL de red por lado. El modelo de producto constante usa reservas virtuales publicadas. No incluye prioridad real, creación de cuentas, fallos de envío, tarifas especiales ni cambios posteriores causados por nuestra propia orden.

Solo se aceptan eventos compatibles con el formato comprobado, cotización SOL nativa, reserva virtual adicional de 30 SOL y tarifa positiva. El RPC público puede omitir mensajes, retrasarse o desconectarse. La hora usada es la de recepción local. No se inventa una venta si no aparece una nueva cotización. Una sesión corta no permite estimar rentabilidad diaria.

ajustar.py compara 96 reglas en tres ventanas consecutivas de la primera sesión, reiniciando el saldo en cada una, con costes normales y de estrés. Exige diez cierres normales acumulados, ninguna posición pendiente y resultado positivo en las seis pruebas. Ninguna pasó. La variante exploratoria se eligió por el mejor peor resultado y después por la media. Quedó congelada en laboratorio.py antes de la segunda sesión. No se recomienda operar con dinero real.

Documentación técnica
- https://solana.com/docs/rpc/websocket/logssubscribe
- https://github.com/pump-fun/pump-public-docs/blob/main/idl/pump.json
- https://pump.fun/docs/fees

## Versión 1 · reproducción histórica en USD
# Simulador de Pump.fun

Desde esta carpeta en PowerShell con Python 3.11 o posterior, reproduce la prueba sin conexión con

    python simula.py datos-20261229-003017

Para obtener otra muestra pública y evaluarla cuando termine la descarga

    python -m pip install requests
    python captura.py
    python simula.py

La API puede limitar las solicitudes. Comprueba el recuento de mercados si aparecen errores. Cada captura se guarda en su propia carpeta. La simulación sobrescribe solo los CSV de esa captura. Ejecuta las pruebas con python -m unittest.

## Datos y ejecución

GeckoTerminal, red Solana, DEX pump-fun. Se toma la primera página de mercados, solo pares contra SOL, y una página de operaciones por mercado. Los JSON conservan la respuesta para auditoría. Los datos están seleccionados por el proveedor y las ventanas temporales varían por mercado. Cada segundo se representa por el precio medio en USD ponderado por volumen, excluyendo registros anómalos. Las operaciones públicas son una aproximación al precio disponible. Pueden incorporar costes en el propio precio. No se reconstruyen reservas, prioridad de bloque, comisiones especiales de lanzamiento, fallos de red ni impacto real de la orden.

Se parte de 100 USD independientes por escenario, una posición de 5 USD cada vez. Por lado se descuenta un 1,25 % de comisión estimada, 0,5 % de deslizamiento y 0,005 USD de red supuestos. La entrada y salida esperan el siguiente segundo disponible como mínimo. La entrada caduca tras 5 segundos. Se solicita salida por objetivo neto, pérdida del 5 % o tiempo transcurrido, al observar un precio. La ejecución puede demorarse y empeorar. Una posición sin cierre se registra con recuperación cero como escenario adverso. La caída se mide sobre saldos al cierre, sin valorar oscilaciones intraposición. En estrés se usa un 1 % de deslizamiento por lado y 2 segundos de demora mínima.

## Evaluación

La primera mitad de mercados se divide cronológicamente por observaciones en 60 % para ajuste y 40 % para exploración. La segunda mitad se reserva para control por mercado, puede coincidir en fechas. No representa una prueba futura. La configuración base sigue subidas con al menos 65 % de volumen comprador. Los impulsos negativos buscan una caída seguida de un repunte con al menos 70 % comprador en el último segundo observado. Ambas exigen 5 USD de volumen y dos segundos con actividad en la ventana.

variantes.csv compara 162 combinaciones. Se prioriza alcanzar 10 operaciones y luego el saldo menos la mitad de la caída máxima. Si ninguna alcanza 10, se prioriza el mayor número de operaciones. Las demás tablas detallan cada ejecución con tiempos Unix UTC. El motivo indica qué disparó la salida, aunque el resultado final cambie de signo. control.csv es la evaluación reservada y control_estres.csv su prueba de sensibilidad. Una nueva captura vuelve a ajustar el modelo. Para repetir las reglas originales usa la carpeta indicada arriba.

Fuentes
- https://api.geckoterminal.com/api/v2/networks/solana/dexes/pump-fun/pools
- https://docs.coingecko.com/reference/pool-trades-contract-address
- https://pump.fun/docs/fees



