# Bloque 1 de 4: procedencia, base histórica y extracción SQL

Verificación realizada el **7-12-2026**, entre 01:45 y 02:15 UTC, en la EC2
cuya huella SSH ED25519 coincidió con la conocida. Rama de trabajo:
`feat/004-colab-datos-sql`, basada en `docs/004-colab-rubrica` (`66ebc75`).
Esta evidencia acredita T001–T008. La prueba desde la **interfaz de Colab**
corresponde al bloque 4; la ejecución de este bloque fue en Jupyter de EC2.

## Puertas de seguridad y procedencia

1. Antes de escribir: 2,0 GB libres en `/`, 2.168 MiB de memoria disponible;
   siete contenedores en marcha. Kafka figuró temporalmente `unhealthy` durante
   el diagnóstico, sin reinicio ni cambio de configuración. Learner Lab mostraba
   3 h 53 min restantes, según el usuario. Se inspeccionaron esquema, vistas,
   permisos y recuentos reales con una transacción SQL `READ ONLY`.
2. Los 35 `original.geojson.gz` de la captura cargada se localizaron bajo
   `evidence/002-ingesta-usgs-persistencia/analytics-catalog-2026-12-01/` en
   EC2. `python3 tools/usgs_history.py verify <directorio> --years 2024 2025
   2026` validó planes, continuidad, filtros, SHA-256 comprimido y descomprimido
   y pares únicos: **12 + 12 + 11 intervalos**, **14.175 + 18.302 + 14.969
   pares/IDs**. `tools/load_analytics_history.py verify` comparó los pares
   `(event_id, updated)` de cada intervalo con PostgreSQL y halló 47.446 pares
   y 47.446 IDs actuales. La copia local anterior de doce originales de 2025
   no se usó para el backfill.
3. El catálogo de países utilizado por el consumidor y montado en EC2 tiene
   SHA-256 `6866c877d39cba9c357620878839b336d569f8c662d3cfab4cb1dbe2d39c977f`.
   Es el contenido canónico del archivo versionado
   `frontend/public/datos/paises.geojson` (177 `ADM0_A3` únicos). El archivo de
   trabajo en Windows cambia solo el último LF a CRLF; el hash del blob de Git
   coincide con el de EC2. Este hash identifica exactamente la versión usada;
   no se infiere una versión upstream de Natural Earth que no esté documentada.
4. Se hizo un `pg_dump -Fc` de toda la base operativa, junto con copia de los
   35 originales y del catálogo, bajo un directorio privado de respaldo fuera
   de Git (`/home/ec2-user/observatorio-backups/colab-004-20261207/` y
   `C:\Users\David\Desktop\observatorio-backups\colab-004-20261207\`). Los
   tres archivos pasaron `sha256sum -c SHA256SUMS` en EC2 y tras copiarse al PC.
   `pg_restore --list` leyó el volcado y
   se restauró en `observatorio_004_ensayo`: 47.446 IDs históricos. Esta
   restauración demuestra que el respaldo es utilizable sin tocar producción.
5. Se ejecutó `preflight` en la base aislada y en la activa. Coteja hashes de
   checkpoints, cobertura, claves, tiempo, magnitud, profundidad y coordenadas
   de cada feature con `event_version`. Si falta o difiere un par, aborta antes
   de crear tablas.

Forma reproducible de los comandos ejecutados desde el clon de EC2; la ruta
privada del respaldo se sustituye por un marcador y los archivos de migración
se montan desde el commit, sin imprimir variables de entorno:

```bash
python3 tools/usgs_history.py verify \
  evidence/002-ingesta-usgs-persistencia/analytics-catalog-2026-12-01 \
  --years 2024 2025 2026
docker compose run --rm --no-deps -v "$PWD/tools:/tools:ro" consumer \
  python /tools/load_analytics_history.py verify \
  /evidence/002-ingesta-usgs-persistencia/analytics-catalog-2026-12-01
docker exec observatorio-sismico-postgres-1 pg_dump \
  -U observatorio -d observatorio -Fc > /ruta-privada/observatorio.dump
docker exec -i observatorio-sismico-postgres-1 pg_restore \
  -U observatorio -d observatorio_004_ensayo --exit-on-error \
  --no-owner --no-acl < /ruta-privada/observatorio.dump
docker compose run --rm --no-deps \
  -v "$PWD/tools:/audit:ro" \
  -v "$PWD/analytics/004_colab_source.sql:/migration.sql:ro" \
  consumer python /audit/colab_history_source.py preflight \
  /evidence/002-ingesta-usgs-persistencia/analytics-catalog-2026-12-01
```

Para el ensayo se añadió `-e POSTGRES_DB=observatorio_004_ensayo` al comando
`docker compose run` y se cambió `preflight` por `apply`; se ejecutó dos veces.
En producción se usó `apply` sin ese cambio de base. La inspección inicial del
esquema y recuentos se hizo con `BEGIN TRANSACTION READ ONLY` y consultas a
`information_schema.columns`, `pg_class`, `has_table_privilege`,
`analytics_history.event_current` y `analytics_history.checkpoint`.

## Migración aditiva y ensayo

[`analytics/004_colab_source.sql`](../analytics/004_colab_source.sql) crea
`reference.country` con PK por `country_id` y
`analytics_history.event_original` con PK/FK `(event_id, updated)`, FK al
checkpoint y `original_jsonb NOT NULL`. Se eligió una tabla 1:1 para **no
reescribir** `analytics_history.event_version`, ni tocar tablas live/replay.
[`tools/colab_history_source.py`](../tools/colab_history_source.py) toma cada
feature USGS de los archivos verificados, lo compara con la fila normalizada,
lo carga en una tabla temporal y realiza un `INSERT ... ON CONFLICT DO NOTHING`
en una transacción. Después compara la tabla completa con esa fuente temporal;
una colisión con JSON o procedencia distinta provoca rollback. Solo se concede
`SELECT` sobre las tablas nuevas a `observatorio_reader`.

La primera aplicación en la base **aislada** insertó 47.446 originales y 177
países. La segunda insertó **0** originales. En ambas hubo cero JSON ausentes,
cero diferencias de coordenadas, cero códigos de país asignados sin referencia
y 47.446 filas/IDs tras el `LEFT JOIN`. Solo entonces se aplicó en la base
activa; dio los mismos controles. No se recargó el histórico, no se rebobinó
Kafka y no se modificaron tablas de Angular, API o Metabase.

Una reversión, si fuera necesaria, empezaría con el volcado recuperable y una
restauración en base aislada para volver a verificar recuentos. La migración no
alteró las tablas anteriores; tras comprobar dependencias, se pueden retirar
los permisos y las dos tablas nuevas en una transacción. **No se ejecutó una
reversión en producción.** Los originales y el respaldo permanecen fuera de
Git. La base aislada se conserva de momento para diagnóstico.

## Antes y después observados

| Medida | Antes | Después | Interpretación |
|---|---:|---:|---|
| IDs históricos actuales | 47.446 | 47.446 | Sin pérdida ni duplicación |
| Versiones históricas `(id,updated)` | 47.446 | 47.446 | Sin reescritura |
| Sin país asignado | 36.374 | 36.374 | Se conserva `NULL`; no equivale automáticamente a mar |
| Checkpoints completos | 35/35 | 35/35 | 2024: 12; 2025: 12; 2026: 11 |
| `event_original` | Inexistente | 47.446 | JSONB del feature USGS auténtico, 49 MB con índice |
| `reference.country` | Inexistente | 177 | Clave `ADM0_A3` única |
| Tamaño de la base `observatorio` | 52 MB | 102 MB | Aumento principalmente por originales e índice |
| Live actual | 1.309 | 1.317 | El productor siguió activo; variación independiente |
| Replay actual | 0 | 0 | Sin intervención |
| Espacio libre EC2 | 2,0 GB | 1,1 GB | Incluye respaldo, base de ensayo e imagen nueva de Jupyter |
| Memoria disponible EC2 | 2.168 MiB | 1.170 MiB | Mediciones instantáneas, no capacidad garantizada |

## Extracción SQL y pruebas de aceptación

[`dashboard.py`](../analytics/notebooks/dashboard.py) utiliza SQLAlchemy
`postgresql+psycopg2`, toma `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER` y
`PGPASSWORD` del entorno, ejecuta una transacción `REPEATABLE READ, READ ONLY`
y libera la conexión y el engine. La parte decisiva de `SQL_EVENTS` es:

```sql
SELECT c.event_id, c.event_time, c.mag, c.depth_km,
       (o.original_jsonb #>> '{geometry,coordinates,0}')::double precision AS longitude,
       (o.original_jsonb #>> '{geometry,coordinates,1}')::double precision AS latitude,
       r.country_id
FROM analytics_history.event_current AS c
JOIN analytics_history.event_original AS o
  ON o.event_id = c.event_id AND o.updated = c.updated
LEFT JOIN reference.country AS r ON r.country_id = c.country_id
WHERE c.event_time >= :start_ms AND c.event_time < :end_ms AND c.mag >= 4
ORDER BY c.event_time, c.event_id;
```

El JOIN 1:1 con `event_original` tiene una comprobación explícita de cardinalidad
frente a `event_current`; si falta un original, la exportación falla. La PK de
`reference.country` impide multiplicar filas. La comprobación SQL posterior
dio **47.446 filas, 47.446 IDs, 36.374 sin país y cero códigos asignados sin
referencia**. La comparación SQL de las coordenadas extraídas del JSON con las
columnas existentes dio **cero diferencias**. No se usa CSV, `SELECT *`, JSON
reconstruido ni credenciales literales.

[`tests/colab_sql_reader.py`](../tests/colab_sql_reader.py), ejecutado en el
Jupyter reconstruido, confirmó usuario efectivo `observatorio_reader`,
47.446 filas, los tres recuentos anuales, 36.374 sin país, HTML generado,
`SELECT` de las dos tablas nuevas, `INSERT` denegado y engine liberado.
Después de la ejecución, `pg_stat_activity` mostró **0 conexiones** del lector;
los 47.446 JSON almacenados tenían **0** discrepancias de `id` y `updated`
respecto de su clave de versión.
`nbconvert --execute` ejecutó las seis celdas del cuaderno en Jupyter de EC2
con **cero errores** y modo `sql_ec2`; el HTML exportado tenía 183.999 bytes,
SHA-256 `17648aae5d687a0dec6151949e35fc358411d1c5cb475204d9f78d7b40875d6c`,
fecha `2026-12-07T02:13:30Z` y recuentos 14.175/18.302/14.969. Este archivo
es una nueva instantánea **en EC2**; no se publicó en el enlace público.
`tests/observatorio_colab_mode.py` y `tests/dashboard_e_snapshot.py` pasaron
localmente. Ninguna de estas pruebas se presenta como «Ejecutar todo» en Colab.

## Servicios y límite de este bloque

A las 02:14 UTC, `docker compose --profile analytics --profile bi ps` mostró
**sanos los siete servicios**: PostgreSQL, Kafka, productor, consumidor, API,
Jupyter y Metabase. Solo se reconstruyó y recreó Jupyter. Metabase respondió
`{"status":"ok"}` en `/api/health`; no se revisaron aún sus consultas ni se
alteraron sus datos. Kafka pasó de un estado `unhealthy` transitorio a `healthy`
sin intervención.

T001–T008 tienen evidencia en este documento. El bloque 2 debe añadir la
auditoría de tipos/nulos/rangos/duplicados **antes** de limpiar, decisiones de
tratamiento, fecha UTC, mes y rangos derivados, un DataFrame agregado por
gráfico, KPI con contexto y las visualizaciones de Atlas E. El filtrado exacto
del HTML es el bloque 3 y la ejecución desde la interfaz de Colab, el bloque 4.
