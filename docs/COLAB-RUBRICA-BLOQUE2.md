# Rúbrica Colab y Atlas: bloque 2 (T009–T017)

**Fecha de la prueba:** 7-12-2026. **Rama:** `feat/004-colab-datos-sql`.
La consulta nueva se ejecutó en Jupyter de EC2 como `observatorio_reader` a las
**2026-12-07 03:07:11 UTC**. El corte exclusivo del catálogo es
**2026-12-01 00:00 UTC**. El HTML se generó a las **03:07:18 UTC**.
La URL pública todavía servía una instantánea anterior, generada el
**2026-12-01 22:54:48 UTC** (HTTP 200 comprobado el 7-12-2026).
Crear el HTML en EC2 no publica esa versión.

## Resultados reproducibles

| Tarea | Evidencia observada | Queda para otro bloque |
|---|---|---|
| T009 | El cuaderno enseña tipos, nulos, rangos y duplicados antes de preparar. 47.446 filas e IDs únicos; 0 duplicados; 36.374 países nulos, 1 lugar nulo, 0 profundidades nulas. Profundidad mínima −0,07 km preservada. | — |
| T010 | Fecha UTC, mes, rango de magnitud y de profundidad derivados sin perder IDs ni cambiar los nulos. DataFrames `map`, `monthly`, `countries`, `mag`, `depth`; los cuatro recuentos de 2025 suman 18.302 y la muestra contiene 360. SQL y DataFrame concuerdan para cada año. | — |
| T011 | Contrato HTML: 47.446 hechos `[epoch_ms, mag, profundidad, lon, lat, país, lugar, rango_hash]` y diccionario de países. 4.780.333 bytes, heap 14,5 MiB. No necesita EC2, credenciales ni red al abrirse. | Probar en un teléfono físico si se exige medir hardware real. |
| T012 | Los filtros de periodo, magnitud y país afectan a cuatro KPI y cinco visualizaciones. Cinco cruces contrastados con pandas sobre SQL; 2026/M≥6/sin país = 113; 2025/M5/USA = 6; 2024/M≥7/ESP = 0. | Prueba interactiva final en Colab (T018). |
| T013 | Muestra de hasta 360 IDs por hash después del filtro, con muestra/universo y advertencia de densidad. Tooltip con lugar, UTC, magnitud y profundidad o «sin dato». | — |
| T014 | Recuento frente al periodo anterior equivalente en 2025 y enero–noviembre de 2026; 2024 y todo el catálogo muestran media mensual y ausencia de comparación previa. Los otros KPI muestran proporción M≥6, umbral M7 y referencia de 70 km con denominador conocido. Sin porcentaje con denominador cero. | — |
| T015 | Atlas E conserva cuatro KPI arriba y mapa principal. Se añadieron línea mensual, ranking descendente, rangos M y rangos de profundidad: cinco vistas en total, barras desde cero. | — |
| T016 | Chrome sin red: escritorio 1440 px y móvil emulado 390 px sin desbordamiento horizontal ni errores JS. Capturas revisadas. Línea móvil redibujada con etiquetas legibles. | Prueba en teléfono físico opcional. |
| T017 | Tres conclusiones calculadas en el cuaderno y recalculadas en HTML según filtros, con periodo, denominador y límite de interpretación. | — |

El cuaderno se ejecutó de principio a fin con `jupyter nbconvert --execute` en la
imagen Jupyter ya instalada, sin reconstruirla. La rama ejecutada fue
`feat/004-colab-datos-sql`; no se repitieron migración, respaldo, restauración
ni auditoría exhaustiva de originales. El modo `demo_publica` se ejecutó con y
sin conexión y sin variables SQL.

## Cifras de la instantánea

| Año o ventana | IDs |
|---|---:|
| 2024 completo | 14.175 |
| 2025 completo | 18.302 |
| 2026 enero–noviembre | 14.969 |
| Total | 47.446 |

En **2025 completo, M≥4 y todos los países**, 18.302 IDs son un **29,1 %**
más que los 14.175 de 2024 completo con la misma duración y umbral. La
cobertura del catálogo puede variar. **145 de 18.302** llegaron a M≥6
(**0,8 %** del conjunto filtrado). La profundidad mediana fue **20,9 km**
entre **18.302 de 18.302** profundidades conocidas; no informa por sí sola
de exposición, vulnerabilidad o riesgo. Estas conclusiones corresponden a
la consulta de las 03:07:11 UTC; el HTML las recalcula al filtrar.

## Tamaño, tiempo y límites de la prueba

Se probaron archivos `file://` con Chrome headless en este PC, una vista
de 1440×900 y emulación móvil de 390×844, sin peticiones HTTP externas.
El HTML final ocupa **4.780.333 bytes**. Carga observada: **453 ms** en
escritorio y **337 ms** en emulación móvil; heap JS tras la carga:
**14,5 MiB** en ambas. Render inicial: 86,3 y 66,6 ms. Las cinco
combinaciones de filtros tardaron **4,2–50,9 ms**. Estos tiempos describen
Chrome en el PC, no garantizan la misma latencia en un teléfono físico.
El contrato de hechos completos fue viable con este tamaño y memoria; no
se necesitó otro formato. La muestra cartográfica nunca se usa para KPI.

Respecto al Atlas E anterior, la cabecera incorpora objetivo, tres filtros y
procedencia con tres fechas separadas. Los cuatro KPI siguen arriba, ahora con
contexto visible en cada uno. El mapa continúa como vista principal y sus
puntos se eligen después del filtro. Bajo él aparecen línea mensual y ranking
de países; las dos distribuciones conservan sus rangos y ahora incluyen
«Sin dato» cuando procede. Se añadió una sección de conclusiones que cambia
con los filtros. En móvil se apilan los controles y gráficos y se redibuja
el eje temporal al ancho de pantalla.

El oráculo pandas contra SQL obtuvo 14.175 (2024/todo/todo), 113
(2026/M≥6/sin país), 6 (2025/M5/USA), 40 (todo/M≥7/todo) y 0
(2024/M≥7/ESP), iguales al navegador. Todos los agregados se reconciliaron
con cada conjunto filtrado. El caso vacío muestra 0 registros, barras
vacías, 0 puntos y ningún porcentaje inventado.

## Entrega local y paso siguiente

- Cuaderno fuente: `analytics/notebooks/observatorio.ipynb`.
- Cuaderno ejecutado en EC2: `analytics/notebooks/observatorio-004-b2-ejecutado.ipynb`.
- HTML autónomo local: `analytics/notebooks/observatorio-dashboard.html`.
- Capturas: `docs/capturas/atlas-004-escritorio.png` y `atlas-004-movil.png`.

Los siete contenedores (`api`, `consumer`, `jupyter`, `kafka`,
`metabase`, `postgres`, `producer`) terminaron `healthy`; sin
reinicios. Quedaban **1,1 GB libres** en la raíz de EC2 y aproximadamente
1.018 MiB de memoria disponible. La URL pública no se actualizó.

**Bloque siguiente:** abrir Colab con EC2 activa, conectar el runtime privado
según `docs/COLAB-RUNTIME-EC2.md` y pulsar «Ejecutar todo» en Colab
(T018), comprobando usuario, horas UTC, recuentos, HTML y ausencia de errores.
Después se ensayará por separado el modo Colab alojado con EC2 apagada
y la matriz final de criterios (T019–T020). El enlace de Colab no incluye
el runtime ni sus credenciales.
