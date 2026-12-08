# Cierre de la prueba Colab y entrega HTML · 7-12-2026

## T018 · ejecución privada y exportación

David confirmó que, desde Chrome con **Aplicaciones en el dispositivo**
permitidas, conectó Colab al Jupyter privado por SSH y pulsó **Ejecutar todo**.
Vio `sql_ec2`, `current_user = observatorio_reader`, **47.446 filas antes y
después del JOIN**, auditoría, preparación, KPI, cinco gráficos y la celda de
conclusiones terminada. Esta parte es testimonio de la interfaz de Colab; no se
conservó una captura de esa ejecución ni sus salidas completas. El antiguo
enlace **Descargar instantánea HTML** falló en Colab: `/files/...` se resolvía
contra Colab, aunque el archivo estaba en el Jupyter remoto. Se sustituyó por
un enlace al servidor del túnel local. El 8-12-2026 David comunicó que abrió
desde Colab el Atlas de una consulta nueva. Es una comprobación comunicada
por David; aquí no se conserva captura de ese clic.

Comprobación independiente en EC2: la exportación existe en el volumen de
Jupyter (`/home/jovyan/work/observatorio-dashboard.html`, montado desde
`/home/ec2-user/observatorio-sismico/analytics/notebooks/`). Se copió al PC.
Ambas copias midieron **4.780.333 bytes** y dieron SHA-256
`f4079b594aa479039ee78054644d81306575bdd072ab6acfbd539a570cd56561`.
El JSON incrustado contiene **47.446 hechos**, `queried_at =
2026-12-07T19:47:38Z` y `generated_at = 2026-12-07T19:48:04Z`. Estas horas
proceden del HTML, no de una captura de Colab. No se encontraron patrones de
token, PEM ni `PGPASSWORD` en la exportación. David abrió el archivo local en
Chrome y obtuvo **113 registros** con 2026, M≥6 y «Sin país», igual que el
oráculo de [bloque 2](COLAB-RUBRICA-BLOQUE2.md).

El cuaderno, `dashboard.py`, JavaScript y plantillas son **código versionado**.
`analytics/notebooks/observatorio-dashboard.html` es una **exportación
generada, excluida de Git**. Los originales USGS, token y PEM también están
fuera de Git. La versión pública de Sites es otro artefacto generado: lleva
los mismos hechos y horas, con un rótulo de instantánea neutral que sustituye
la referencia al sitio anterior incluida al exportar.

## Respaldo público, Metabase y publicación

La prueba breve del modo `demo_publica` pasó con red y sin red simulada: se
identificó como datos ya exportados, no importó el módulo SQL y no atribuyó
una consulta nueva a Colab alojado. El HTML local es autocontenido y funcionó
como archivo en Chrome según la comprobación de David; los filtros sin red y
la visualización de escritorio/móvil ya estaban acreditados en bloque 2.
El 8-12-2026 David comunicó que probó `demo_publica` con EC2 apagada. No hay
captura de esa ejecución ni comprobación nueva de los filtros del HTML sin red;
por ese límite, T019 no se marca como completamente acreditada.

Metabase respondió `{"status":"ok"}` y conserva la pregunta 40,
«Terremotos históricos por mes». La llamada nueva a su API de ejecución
devolvió **401** sin sesión autenticada. El 8-12-2026 David comunicó que
ejecutó una pregunta con sesión autenticada y vio un gráfico. Es su
comprobación, sin captura ni validación independiente del resultado aquí. No se
creó ningún cuadro ni se modificó Metabase.

El sitio existente de Sites, de acceso público, se actualizó con la
instantánea de la consulta de las 19:47:38 UTC. Versión **3**, despliegue
`appgdep_6b171275ab9081919c7c5fccc3c76249`, confirmado `succeeded`.
La [URL pública](https://atlas-sismico-historico-david-2026.springybunch6.chatgpt.site/)
respondió HTTP 200 y contiene 47.446 hechos, generación
`2026-12-07T19:48:04Z`, rótulo de datos exportados y ningún patrón de secreto
buscado. El HTML publicado difiere del fichero local solo en ese rótulo.

El token privado de Jupyter, visible en una captura anterior, se renovó en
la configuración privada de EC2. Se reinició **solo Jupyter**; el nuevo token
respondió HTTP 200 en `/api/status` y el contenedor quedó `healthy`. No se
conservó el token antiguo para probarlo de nuevo por HTTP; el archivo montado
se sobrescribió y Jupyter reinició con el valor nuevo. El túnel anterior se
cerró. La siguiente sesión requiere ejecutar otra vez
`tools/connect-colab-runtime.ps1`; no se guardó ni mostró ningún token.

## Siete criterios de la rúbrica

| Criterio | Estado y evidencia | Brecha concreta |
|---|---|---|
| 1. Extracción | Cumplido: SQLAlchemy/psycopg2, JSON original, `LEFT JOIN`, lector y 47.446 IDs; [bloque 1](COLAB-RUBRICA-BLOQUE1.md) y testimonio de Colab. | Sin captura de la ejecución interactiva. |
| 2. Limpieza | Cumplido: auditoría previa/posterior, nulos, duplicados, fechas UTC y agregados reconciliados en bloque 2; David vio esas celdas. | — |
| 3. Objetivo y KPI | Cumplido: audiencia, cuatro KPI, referencias y filtros coherentes en bloque 2; vistos en Colab. | — |
| 4. Visualizaciones | Cumplido: mapa, línea, ranking y dos distribuciones en bloque 2; cinco gráficos vistos en Colab. | — |
| 5. Diseño | Cumplido: escritorio y móvil comprobados en bloque 2, cinco vistas y jerarquía Atlas E. | Teléfono físico no probado; no era requisito literal. |
| 6. Interactividad | Cumplido: oráculo de cinco cruces y HTML sin red en bloque 2; David confirmó 113 en el HTML nuevo local. | — |
| 7. Documentación y reproducibilidad | Parcial: fases, tres conclusiones, consulta Colab privada y exportación nueva acreditadas; David comunicó el clic al Atlas y la prueba pública con EC2 apagada. | Sin captura Colab privada ni nueva prueba de filtros sin red. |

**Estado de tareas:** T018 cumplida por la ejecución interactiva confirmada y
el archivo/hora comprobados en EC2; el enlace roto era un fallo de entrega
corregido en el fuente y David comunicó que abrió después el Atlas nuevo desde
Colab. T019 queda parcial: David probó `demo_publica` con EC2 apagada, sin
evidencia nueva de filtros sin red. T020 queda parcial: David vio una pregunta
de Metabase con gráfico tras autenticarse, sin captura ni validación
independiente de esa salida; persiste la brecha de T019. No se repitieron
migración, carga histórica ni pruebas largas.
