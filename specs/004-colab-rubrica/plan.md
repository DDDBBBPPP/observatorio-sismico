# Plan: rúbrica Colab y Atlas E

## Secuencia y puertas de revisión

El usuario autorizó el 7-12-2026 el **bloque 1 de 4**, T001–T008: procedencia,
migración aditiva, `reference.country` y extracción SQL real. Los cuatro bloques
de entrega son: **1** datos y SQL (T001–T008); **2** calidad, derivados, KPI y
gráficos (T009–T010, T014–T017); **3** filtros del HTML (T011–T013);
**4** prueba final en Colab (T018–T020). Las etapas técnicas siguientes explican
las dependencias; las tareas y su estado están en [tasks.md](tasks.md).

### Etapa técnica A — procedencia y diseño de extracción

Inspeccionar el esquema y los permisos **reales** de EC2 con consultas de solo lectura, obtener la ubicación de los 35 archivos originales, verificar SHA-256, cobertura y correspondencia `(event_id, updated)` sin imprimir datos privados. Determinar columnas exactas de `reference.country` y la migración idempotente para guardar `original_jsonb` de origen en `analytics_history.event_version` (o tabla 1:1 de versiones si la revisión del esquema lo requiere). Documentar coste de disco y respaldo antes de aplicar nada. Si falta un original o hay un par ambiguo, detener la migración y registrar el intervalo/ID afectado sin inventar JSON. Entregable: diseño SQL y reporte de reconciliación revisables.

### Etapa técnica B — migración reproducible

Versionar DDL y cargador de originales verificados; crear `reference.country` desde la copia identificada de Natural Earth con `country_id` único, conservar nulos y dar solo lectura al rol. Ensayar en una base restaurada, aplicar en una transacción con controles de pares, JSON, coordenadas y conteos. Antes de ejecutar en EC2, comprobar disco, memoria, respaldo y tiempo restante de Learner Lab. No publicar los originales ni credenciales.

### Etapa técnica C — extracción y calidad del cuaderno

Cambiar el modo privado a SQLAlchemy `postgresql+psycopg2`, leyendo `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER` y `PGPASSWORD` del entorno. Consulta con columnas explícitas, coordenadas con operadores JSON de PostgreSQL y `LEFT JOIN reference.country` sobre la versión actual. Usar una única transacción de solo lectura para extracción y controles; liberar conexión/engine. Añadir Markdown y salidas de calidad previas, decisiones de limpieza, fechas UTC y variables derivadas; reconciliar IDs y agregados para cada visualización. Mantener el modo público inequívocamente rotulado.

### Etapa técnica D — contrato de datos autocontenido y filtros

Preparar un único conjunto filtrable completo para el HTML: como primera opción, hechos compactos por los 47.446 eventos aproximados, con ID, fecha, magnitud, profundidad, país, lugar y coordenadas; todos los KPI y gráficos se recalculan sobre ese mismo conjunto. El mapa puede seguir mostrando una muestra determinista **del conjunto filtrado** y mostrar el tamaño de muestra y del universo. Medir bytes finales, carga, memoria y respuesta en móvil; si no cabe en el presupuesto de EC2/navegador, diseñar agregados multidimensionales que respondan exactamente a todas las combinaciones de filtros y conservar datos de tooltip para puntos. Nunca usar los 360 puntos por año para estimar totales. Probar nulos, país y periodo con un oráculo independiente de SQL/DataFrame.

### Etapa técnica E — diseño Atlas E y narrativa

Conservar identidad visual y mapa central. Propuesta de cinco visualizaciones: mapa, evolución mensual, ranking de países por recuento, distribución de magnitud y de profundidad. Barras de ranking ordenadas por valor y desde cero; intervalos de las distribuciones explícitos. Cuatro KPI con contexto visible para el conjunto filtrado: comparaciones con ventana anterior de duración equivalente donde exista y, cuando no, referencia o umbral definido y explicado. No comparar enero–noviembre con año completo sin aviso. Documentar audiencia y objetivo, paleta de 3–5 colores con significado, títulos, etiquetas y tres conclusiones derivadas de la salida realmente ejecutada. Revisar escritorio y móvil.

### Etapa técnica F — demostración y aceptación

Con Learner Lab activo y la IP actual confirmada, conectar el túnel SSH documentado y el runtime privado desde la interfaz de Colab. Usar «Ejecutar todo» y conservar evidencia sin token de la consulta PostgreSQL, usuario lector, recuentos, corte, hora de consulta, ruta/hash del HTML y comparación con el fichero generado. La hora acredita una consulta nueva, no cambios de cifras por sí sola. Después, probar el Colab alojado y el enlace HTML público con EC2 apagada, demostrando que son una instantánea. Verificar filtros en HTML abierto como archivo sin red, accesibilidad y escritorio/móvil. Revisar Metabase por separado tras esta rúbrica, sin intervenir en sus datos ni rehacerlo.

## Actualización y publicación

`Colab + runtime privado -> consulta SQL -> auditoría/agregados -> nuevo HTML en EC2`. Este paso requiere EC2 encendida, túnel, credenciales del kernel y ejecución del cuaderno. El HTML exportado conserva los datos de esa consulta y funciona luego sin EC2. El runtime normal de Colab solo lee el HTML ya publicado; no regenera ni consulta PostgreSQL. El sitio público cambia únicamente cuando se publique expresamente la nueva exportación. Kafka/live y encender la EC2 no actualizan por sí solos ni el HTML exportado ni el enlace público.

## Riesgos y controles

- **Procedencia JSON:** la tabla analítica versionada perdió el documento original, aunque conserva coordenadas y clave de versión. Exigir archivos históricos verificables y cotejo 1:1. La copia local comprobada de 2025 es antigua y no prueba identidad con la captura de EC2; faltan los 35 originales de esa captura en este clon.
- **LEFT JOIN:** si `reference.country` no existe o tiene claves duplicadas, la consulta falla o duplica eventos. Migración con PK, prueba de cardinalidad y conservación de nulos. El catálogo simplificado deja tierra sin país asignado.
- **Filtros autocontenidos:** un archivo con solo agregados por año y 1.080 puntos no permite filtros combinados exactos. El tamaño final y el rendimiento móvil siguen sin medir.
- **Demostración en clase:** IP de EC2 puede cambiar; el enlace compartido de Colab no comparte kernel privado. Preparar IP actual, túnel, token solo local, prueba «Ejecutar todo» y respaldo estático rotulado antes de la clase.
- **Recursos EC2:** la medición del 1-12-2026 fue 3,5 GB libres tras construir Jupyter; no es capacidad actual. El contenedor Jupyter tiene límite de 1 GB en `compose.yaml`. Medir disco/RAM y tiempo antes de migrar o generar el HTML completo.
- **Evidencia:** un `nbconvert` en EC2 no acredita ejecución desde la interfaz de Colab. Cada modo tendrá captura/registro separado, sin secretos.
