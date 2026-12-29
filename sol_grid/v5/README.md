# BDT V5 · SOL/USDC de papel

Abre [informe.html](informe.html) en el navegador. Puedes alternar entre perfiles y desplegar el historial. Todo el dinero es ficticio. El programa solo recibe datos públicos. La V4 y sus resultados están disponibles en la carpeta superior.

## La cuenta que ya teníamos

El punto de partida de la comparación fue el cierre simulado de V4 del 31 de diciembre de 2025. Había 1.142,48 USDC en caja y 0,338 SOL valorados en 42,02 USDC tras costes. El patrimonio total era 1.184,50 USDC. Todas las filas parten de ahí y terminan el 27 de diciembre de 2026 UTC.

| Regla | Cambio en USDC | Retorno | Caída máx. a cierres de minuto | Compras nuevas rentables | Abiertas al final |
|---|---:|---:|---:|---:|---:|
| V4 | −28,06 | −2,37 % | 8,87 % | 95 de 98 | 4 |
| V5 activa | +2,00 | +0,17 % | 0,53 % | 12 de 19 | 0 |
| V5 selectiva | +2,43 | +0,20 % | 0,39 % | 8 de 8 | 0 |
| V5 activa sin plazo | −21,84 | −1,84 % | 2,70 % | Sin compras | 1 |

**La mejora principal fue reducir el dinero inmovilizado.** Las variantes con plazo aceptaron una pérdida de 7,94 USDC al vender el lote antiguo. El precio al inicio ya reflejaba una pérdida latente de 7,95. Al liberar ese lote quedaron 1.184,51 USDC. Hacer las 19 compras posteriores aportó otros 1,99 USDC. V4 logró más aciertos, pero la pérdida abierta creció más que los beneficios de las ventas. Los perfiles cambian tanto la regla de compra como el tamaño total expuesto y la forma de vender. La comparación no permite atribuir el resultado a un único cambio.

**Aún es una investigación.** En la migración, la activa dio beneficio en 31 de 48 escenarios (peor −9,41 USDC, mejor +6,76). En los 12 con cuatro minutos adicionales de demora perdió dinero. La selectiva solo ganó en 15 de 48 escenarios. La activa tuvo 5 meses positivos, 3 negativos y 4 sin cambios. No se alcanzaron los objetivos del 80 % de meses positivos y el 90 % de escenarios rentables. Las 48 combinaciones se solapan. La cifra de aciertos no estima una probabilidad futura.

## Arranque rápido en Windows

Desde PowerShell, en la carpeta **sol_grid** descomprimida, usa Python 3.11 o 3.12 de 64 bits. Estos comandos crean un entorno para V5. La instalación se hace una vez.

```powershell
py -3.12 -m venv .venv5
.\.venv5\Scripts\python.exe -m pip install -r v5\requirements.txt
.\.venv5\Scripts\python.exe -m v5.papel --cuenta ejemplo_activa.sqlite --ver
```

Con Python 3.11, cambia el selector de la primera línea a `-3.11`. En Linux o macOS usa `python3 -m venv .venv5` y sustituye el ejecutable de Windows por `.venv5/bin/python`.

En el ZIP ya viene una **cuenta de ejemplo** que reproduce 639 ventas V4 hasta 2025 y 20 ventas V5 de 2026, contando la heredada. Tiene 1.186,50 USDC, sin compras abiertas. Para seguir el mercado con ese saldo ejecuta lo siguiente. Ctrl+C detiene el proceso. Reanuda con el mismo comando y el mismo archivo. No hace falta repetir la instalación ni reconstruir la historia.

```powershell
.\.venv5\Scripts\python.exe -m v5.papel --cuenta ejemplo_activa.sqlite
```

Si partes solo del parche Git, crea el ejemplo una vez con `python -m v5.papel --cuenta ejemplo_activa.sqlite --ejemplo`. En los demás ejemplos `python` designa el ejecutable del entorno V5.

### Continuar otra cuenta sin reiniciarla

Usa el directorio de tu propia simulación V4 que contenga `diario.csv` y `abiertas.csv` del mismo corte. Detén primero la V4 para copiar un estado consistente. La carpeta `continuo` del paquete es una simulación histórica distinta que termina el 27 de diciembre de 2026 con cuatro compras pendientes. La carpeta original se lee sin modificarla. No importes encima de un archivo existente.

```text
python -m v5.papel --crear activa --desde-v4 RUTA_DE_TU_CARPETA --cuenta mi_cuenta.sqlite
python -m v5.papel --cuenta mi_cuenta.sqlite --ver
python -m v5.papel --cuenta mi_cuenta.sqlite
```

**Al elegir un perfil con plazo, una posición que ya excedió su plazo intentará venderse con la siguiente operación válida, incluso con pérdida.** Si prefieres exigir siempre ganancia usa `--crear sin_plazo`. En ese modo el bloqueo puede ser indefinido. Para una cuenta ficticia independiente de 1.000 USDC omite `--desde-v4`. Los perfiles se fijan al crear la cuenta. El optimizador no sobrescribe perfiles ni reescribe el pasado. Usa una sola instancia por cuenta y conserva una copia de su SQLite con el proceso detenido.

- `--ver` muestra la última marca guardada y termina. No consulta la red.
- `--solo-ventas` evita nuevas entradas. El perfil elegido sigue vigente, incluidos sus vencimientos.
- SQLite guarda caja, posiciones, costes, objetivo, contador de ventas, pausa y último evento. La tabla `eventos` conserva operaciones, observaciones y límites. Las operaciones anteriores a la importación están en el historial V4.
- El WebSocket público de operaciones agregadas alimenta la simulación. El cliente sincroniza indicadores con las últimas 1.000 velas cerradas por REST, exige reloj actualizado, valida los incrementos de precio y cantidad y omite entradas si la señal tarda más de diez segundos en prepararse. Ante cortes reintenta la conexión, sin inventar ejecuciones durante la ausencia. Si recibe datos con retraso, los filtros del par cambian o los datos de entrada no cuadran, puede pausar o detener el seguimiento.
- El programa debe permanecer abierto y conectado para observar operaciones. Ni el informe ni SQLite ejecutan tareas en segundo plano. El seguimiento en vivo no ha sido validado durante 90 días.

## Qué hace la estrategia

Se permite un lote nuevo de hasta 50 USDC o 1 SOL, el menor de los dos, con una reserva de 700 USDC. Las compras heredadas bloquean entradas hasta vaciar ese inventario. V4 admitía seis lotes de 50. No se promedia a la baja ni se aumenta la apuesta tras perder. Cada cierre de minuto permite preparar una oferta limitada válida durante el minuto siguiente. Se compara con el cierre de cuatro horas antes. La distancia es el máximo del mínimo de la tabla y tres veces el rango verdadero relativo suavizado con una media exponencial de 60 minutos. Si alcanza 10 %, se omite la oferta.

| Perfil | Caída mínima en 4 h | Distancia mínima | Meta neta | Intentar liquidar a partir de |
|---|---:|---:|---:|---:|
| activa | 0 % | 1,5 % | 1,2 % | 90 min |
| selectiva | 2 % | 2 % | 0,6 % | 4 h |
| breve | 2 % | 1,5 % | 1,8 % | 4 h |
| amplia | 2 % | 1,5 % | 1,2 % | 72 h |
| sin_plazo | 0 % | 1,5 % | 1,2 % | Nunca |

No se vende durante el minuto de la compra. Un cierre positivo activa una pausa de 30 minutos y una pérdida o empate activa una de 4 horas. El reloj se mide en minutos UTC. El plazo dispara un intento, no garantiza salida ni limita la pérdida. En los datos antiguos, la activa llegó a 118 minutos. Puede tardar más si faltan contrapartidas o conexión, o si el lote cae por debajo del mínimo.

Para el caso base se estiman comisiones del 0,10 % por lado y un margen adverso del 0,03 %. Cantidades a 0,001 SOL y precios a 0,01 USDC. Con operaciones agregadas se omiten los dos primeros segundos de cada minuto y se exige un registro de al menos 1 SOL. Un vendedor agresor debe cruzar la compra por el margen y un comprador agresor debe superar el objetivo por el margen. Las salidas por tiempo usan la primera venta agresora apta, con un descuento adicional y redondeo hacia abajo. Son aproximaciones a la liquidez, no se reconstruye el turno en el libro, ejecuciones parciales ni la disponibilidad exacta de un bid. Descartar cruces de poco volumen también puede excluir compras perdedoras.

## Datos y reproducción

Los informes vienen calculados. Solo si vas a repetir el estudio, usa estas órdenes desde `sol_grid`. Las descargas públicas requieren conexión y aproximadamente 1 GB de espacio libre adicional. El último comando actualiza el HTML.

```text
python -m v5.mercado
python -m v5.mercado --agregados
python -m v5.mercado --agregados --espera 10
python -m v5.mercado --anterior
python -m v5.mercado --anterior --agregados
python -m v5.laboratorio
python -m v5.informe
python -m v5.panel
```

- **Entrenamiento y selección.** Tras una exploración preliminar por velas, el laboratorio reproducible compara 162 configuraciones de plazo amplio y 288 de plazo breve sobre 2024 y 2025, continuos, con dos niveles de costes y demora. Exige retorno positivo en cada año y escenario, caída inferior al 5 % y 40 compras como mínimo en el bienio. La puntuación incorpora retorno, peor bloque de 90 días, frecuencia de bloques positivos, caída y cierres rentables en 24 h. Amplia y breve lideraron la puntuación. De las breves aptas, activa maximiza el mínimo de compras y selectiva maximiza el mínimo de aciertos en 24 h. Empates por puntuación. Las dos últimas fueron elegidas de forma exploratoria después de conocer el comportamiento de 2026. El laboratorio guarda nuevas candidatas en JSON. Los perfiles de seguimiento están fijados en perfiles.py.
- **Comparación principal.** Se conserva la cuenta V4 hasta el 31 de diciembre de 2025, incluyendo la fecha y el coste de la posición. En 2026 se usaron 32.498.263 registros agregados para V5. La referencia V4 conserva la ejecución original por vela. No se reinicia el saldo cada año o mes. El resultado es patrimonio final menos inicial, con el inventario pendiente valorado tras costes. La caída intravela es una estimación conservadora que incluye mínimos del minuto, mientras que la caída a cierres usa los cierres. Los resultados no constituyen una validación independiente de 2026.
- **Otros puntos de partida.** En resumen.csv, `continuo` empieza con el perfil indicado desde enero de 2024 y `2026` mide su cambio durante el último año, sin migración. Los dos primeros años usan velas y un límite del 10 % de volumen. En 2026, `velas` conserva ese método, `cruces` exige operaciones por lado y `demora` añade un minuto y eleva el margen al 0,10 %. Las estadísticas difieren de las de migración porque cambian los saldos iniciales y el inventario.
- **Contraste temporal.** Con las reglas fijadas se evaluó por separado octubre de 2021 a agosto de 2022, 482.400 minutos y 2.236.353 operaciones agregadas. Se descartaron ejecuciones en 344 minutos discordantes sin detener el reloj. La activa ganó 14,17 USDC sobre 1.000, con 38 aciertos de 47 y sin posiciones finales. Se aplicaron los mismos supuestos de costes y redondeo, sin reconstruir las reglas antiguas del mercado. Es otro régimen histórico, no una observación futura.
- **Qué falta.** Para medir estabilidad hace falta dejar los parámetros fijos y observar al menos 90 días nuevos, prolongando la observación si casi no hay compras. Medir por mes el cambio patrimonial neto, la pérdida abierta, las salidas por plazo, el tiempo inmovilizado y los retrasos. La activa no logró las metas de estabilidad del documento adjunto.

Los CSV de `resultados/migracion*` corresponden al informe de cuenta heredada. Los CSV sin ese prefijo corresponden a las simulaciones con perfil fijo desde el primer día. Todos los horarios son UTC. Las columnas de comisiones y margen son proporciones decimales. El factor de beneficio se omite cuando el denominador es cero o al migrar inventario.

Fuentes públicas de Binance · [Archivos y unidades de tiempo](https://github.com/binance/binance-public-data) · [WebSocket](https://github.com/binance/binance-spot-api-docs/blob/master/web-socket-streams.md) · [Filtros](https://github.com/binance/binance-spot-api-docs/blob/master/filters.md). Los manifiestos CSV conservan las URL y las sumas SHA-256 de los archivos procesados.
