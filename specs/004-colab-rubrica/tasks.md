# Tareas: rúbrica Colab y Atlas HTML

Estado: todas las tareas de implementación y aceptación están **pendientes**. La auditoría y creación de estas tres páginas constituyen solo la entrega documental inicial. Cada bloque se revisa antes de pasar al siguiente.

## Bloque 1 — procedencia y esquema (primer bloque recomendado)

- [ ] T001 Confirmar por consulta de solo lectura el esquema, vista, permisos y recuentos actuales de EC2; guardar SQL y resultado sin secretos.
- [ ] T002 Localizar los 35 originales de la captura cargada, validar planes/hashes/intervalos y reconciliar `(event_id, updated)` con `event_version` y `event_current`. Separar expresamente los doce originales locales anteriores de 2025.
- [ ] T003 Diseñar y revisar DDL, backfill, claves, permisos y rollback para JSON original y `reference.country`; verificar catálogo Natural Earth y estimar recursos. No aplicar migración en este bloque.

## Bloque 2 — datos reproducibles

- [ ] T004 Implementar migración versionada e idempotente de `original_jsonb` desde los archivos verificados, con correspondencia 1:1 y rechazo de discrepancias; probarla en copia/entorno controlado.
- [ ] T005 Crear `reference.country` reproducible desde el catálogo elegido, PK por `country_id`, permisos de lectura y pruebas de LEFT JOIN sin pérdida ni multiplicación de IDs.
- [ ] T006 Tras revisar T004–T005 y recursos, aplicar por tandas en EC2 y verificar hashes, cobertura, nulos, coordenadas, recuentos y rollback/restauración documentados.

## Bloque 3 — extracción y preparación

- [ ] T007 Cambiar dependencia y conexión del cuaderno a SQLAlchemy + `psycopg2`, variables de entorno, transacción de solo lectura y `engine.dispose()`; demostrar usuario lector y cierre.
- [ ] T008 Implementar SELECT de columnas necesarias con coordenadas extraídas del JSON original y `LEFT JOIN reference.country`; probar cardinalidad, nulos e IDs frente al origen.
- [ ] T009 Añadir Markdown y auditoría previa de tipos, nulos, rangos y duplicados; justificar reglas y crear fechas UTC, mes y rangos de magnitud/profundidad sin etiquetar todos los nulos de país como mar.
- [ ] T010 Preparar y probar un DataFrame agregado por visualización; reconciliar totales, nulos e IDs tras cada transformación.

## Bloque 4 — datos HTML e interactividad

- [ ] T011 Definir contrato autocontenido de datos completos o agregados exactos; medir tamaño, memoria y latencia en móvil, y justificar la opción elegida.
- [ ] T012 Implementar filtros de periodo, magnitud y país/sin país sobre el universo completo para todos los KPI y gráficos; probar cruces de filtros contra oráculo independiente.
- [ ] T013 Generar muestra del mapa a partir del conjunto filtrado, con tamaño, regla y advertencia de densidad visibles; tooltip con lugar, fecha UTC, magnitud y profundidad.

## Bloque 5 — presentación y conclusiones

- [ ] T014 Añadir objetivo/audiencia, referencias o umbrales para cada KPI y comparaciones de ventanas equivalentes; comprobar mismo filtro y denominador.
- [ ] T015 Mantener Atlas E y completar línea temporal, ranking de países ordenado, distribuciones y mapa en un máximo de 5–7 visualizaciones, con escalas y etiquetas comprobadas.
- [ ] T016 Inspeccionar escritorio y móvil, paleta semántica y jerarquía en Z; registrar capturas y corregir problemas reales.
- [ ] T017 Escribir al menos tres conclusiones calculadas sobre la salida verificada, con corte, filtro, contexto y límite para protección civil.

## Bloque 6 — demostración y cierre

- [ ] T018 Con EC2 activa, ejecutar «Ejecutar todo» **desde Colab** conectado al runtime privado; registrar SQL, usuario, recuentos, hora, HTML generado y ausencia de errores sin exponer token.
- [ ] T019 Con EC2 apagada, ejecutar por separado Colab alojado y abrir HTML público/autónomo; comprobar rótulo de instantánea y filtros sin red.
- [ ] T020 Pasar la matriz de siete criterios uno a uno con evidencia y anotar cualquier condición no acreditada; comprobar Metabase de forma separada más adelante.
