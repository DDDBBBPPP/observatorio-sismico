# Diagnóstico y recuperación de la ingesta en EC2

Ejecutar desde `/home/ec2-user/observatorio-sismico`. La última IP conocida
puede cambiar. No borrar volúmenes ni
`originals/state.json` sin diagnóstico; no imprimir `.env`.

## 1. Medir antes de intervenir

```bash
docker compose ps
stat evidence/002-ingesta-usgs-persistencia/originals/state.json
python3 - <<'PY'
import json
from pathlib import Path
p = Path('evidence/002-ingesta-usgs-persistencia/originals/state.json')
if p.exists():
    data = json.loads(p.read_text())
    print('state_versions=', len(data), 'owner_mode=', oct(p.stat().st_mode & 0o777))
else:
    print('state.json ausente')
PY
docker compose exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"' <<'SQL'
SELECT load_type, source, is_synthetic, count(*)
FROM event_current GROUP BY 1,2,3 ORDER BY 1,2,3;
SQL
docker compose logs --tail 150 producer consumer
docker compose exec -T kafka /opt/kafka/bin/kafka-consumer-groups.sh --bootstrap-server kafka:9092 --describe --group observatorio-consumer
docker compose exec -T kafka /opt/kafka/bin/kafka-get-offsets.sh --bootstrap-server kafka:9092 --topic observatorio-usgs-live --time earliest
docker compose exec -T kafka /opt/kafka/bin/kafka-get-offsets.sh --bootstrap-server kafka:9092 --topic observatorio-usgs-live --time latest
```

Anotar fecha UTC, `CURRENT-OFFSET`, `LOG-END-OFFSET`, `LAG`, primer offset
retenido, último offset, hora del primer `send_confirmed`, primer `ready` del
consumidor, errores/cuarentenas y filas reales. Un `LAG=0` solo dice que el
grupo alcanzó el final; no prueba que leyera el primer lote. Si el grupo no
tiene offset confirmado para live y el primer offset retenido es 0 o menor
que el lote omitido, el `latest` predeterminado anterior pudo saltarlo. Para
demostrarlo hacen falta además registros de publicación y ausencia de
persistencia/cuarentena. Si no hay offsets/logs históricos suficientes, la
causa sigue siendo una hipótesis.

Una respuesta de USGS con `record_count=271` incluye **todos los features**
de esa consulta, no equivale a 271 terremotos persistibles ni a 271 IDs nuevos.
El productor excluye tipos distintos de `earthquake`, omite versiones ya
anotadas en `state.json` y publica revisiones de IDs existentes. Contar por
separado:

```bash
docker compose exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"' <<'SQL'
SELECT load_type, count(*) AS versiones,
       count(DISTINCT event_id) AS ids_unicos,
       count(*)-count(DISTINCT event_id) AS revisiones_adicionales
FROM event_version WHERE source='usgs' AND NOT is_synthetic
GROUP BY load_type ORDER BY load_type;
SELECT count(*) AS live_actual FROM event_current
WHERE load_type='live_feed' AND source='usgs' AND NOT is_synthetic;
SELECT count(*) AS replay_actual FROM replay_event_current;
SQL
```

Para comparar una respuesta del feed **actual** con las versiones persistidas
sin escribir datos, ejecutar y repetir tras un ciclo de consulta:

```bash
docker compose run --rm --no-deps -v "$PWD/tools:/tools:ro" consumer python /tools/compare_feed_db.py
```

La herramienta informa features totales, terremotos, IDs y pares
`(event_id,updated)` únicos, versiones en PostgreSQL, revisiones adicionales
y pares de la instantánea que aún faltan. Compara con `event_version`, no solo
con `event_current`. El feed
es una ventana móvil: una nueva respuesta no reconstruye exactamente la
respuesta anterior ni permite inferir cuántas revisiones ocurrieron antes.

## 2. Recuperar solo según el diagnóstico

### Primer lote del 30 de noviembre de 2026

`tools/recover_live_batch.py` se limita al run
`run-cd2b302cdc824c85a0846139844051cd` y a los offsets 0–273 de la partición 0
de `observatorio-usgs-live`. `capture` obtiene las claves y valores originales
por asignación directa de la partición y con los commits deshabilitados.
`apply` usa la persistencia `live_feed` en una sola transacción y comprueba
los 274 pares, los 255 IDs nuevos y las 19 revisiones vigentes antes de
confirmarla. Una repetición tras una recuperación completa valida el lote
y devuelve `already_recovered`. Una recuperación parcial aborta.

1. Comprobar el espacio en disco y crear un directorio privado de respaldo
   fuera del repositorio. Guardar un `pg_dump --format=custom`, comprobar
   su índice con `pg_restore --list` y copiar el `response.json` de ese run.
   Conservar también una copia de `state.json`.
2. Desde el directorio de Compose, cargar el código revisado en `runner` y
   usar `backup` para el directorio privado. Capturar y verificar las copias.

   ```bash
   docker compose exec -T consumer python -B -c "$runner" capture </dev/null > "$backup/kafka-live-0-273.json"
   (cd "$backup" && sha256sum postgres.dump response.json state.json kafka-live-0-273.json > SHA256SUMS && sha256sum -c SHA256SUMS)
   ```

3. Restaurar el volcado con `pg_restore --exit-on-error --single-transaction`
   en una base aislada. Ejecutar el mismo script con la imagen del consumidor
   conectada exclusivamente a esa base y con el catálogo de países y el
   original montados en modo de solo lectura. Montar el original en
   `/evidence/002-ingesta-usgs-persistencia/originals/<run_id>/response.json`.
   Pasar el archivo Kafka por stdin en cada una de las tres comprobaciones,
   `apply`, `verify` y un segundo `apply`. Deben devolver respectivamente
   `applied`, `verified` y `already_recovered`, con el mismo estado final.
4. Verificar de nuevo los hashes y el original de producción. Solo si el
   ensayo pasa, ejecutar `apply` en producción y comprobar el resultado.

   ```bash
   docker compose exec -T consumer python -B -c "$runner" apply < "$backup/kafka-live-0-273.json"
   docker compose exec -T consumer python -B -c "$runner" verify --api-url http://api:8000 < "$backup/kafka-live-0-273.json"
   docker compose exec -T kafka /opt/kafka/bin/kafka-consumer-groups.sh --bootstrap-server kafka:9092 --describe --group observatorio-consumer
   ```

   Revisar los incrementos de versiones e IDs frente al inicio de la
   transacción, el lag y la cuarentena. La ingesta sigue activa y los
   totales acumulados pueden avanzar durante las comprobaciones. Si una
   comprobación falla, detenerse antes de la fase siguiente y conservar los
   informes y las copias.

### Recuperación general mediante el grupo Kafka

Primero aplicar el commit de ingesta y construir el consumidor. Si Kafka aún
retiene los mensajes ausentes y sus `original_reference` siguen presentes y
verificables, detener solo productor y consumidor, hacer una copia de
`state.json` y revisar la simulación de offsets:

```bash
docker compose stop producer consumer
cp -p evidence/002-ingesta-usgs-persistencia/originals/state.json "evidence/002-ingesta-usgs-persistencia/originals/state.json.backup.$(date -u +%Y%m%dT%H%M%SZ)"
docker compose exec -T kafka /opt/kafka/bin/kafka-consumer-groups.sh --bootstrap-server kafka:9092 --group observatorio-consumer --topic observatorio-usgs-live --reset-offsets --to-earliest --dry-run
```

Si la simulación apunta a los mensajes que faltan, ejecutar el mismo comando
con `--execute` en lugar de `--dry-run`; después:

```bash
docker compose up -d --no-deps consumer
docker compose logs --tail 100 consumer
docker compose up -d --no-deps producer
docker compose ps
```

La clave única `(event_id,updated)` hace idempotente la repetición; comprobar
filas, cuarentena y offsets tras el procesamiento. **No mover `state.json`**
si Kafka conserva los mensajes: ese archivo registra envíos confirmados, no
es el offset del consumidor. Si Kafka ya no los retiene, verificar primero
originales disponibles y feed actual. Solo entonces parar el productor,
respaldar el archivo con `cp -p` (usar `sudo` si la propiedad lo exige) y
renombrarlo con `mv`/`sudo mv` para forzar republicación de la ventana actual.
Esto no recupera eventos que salieron del feed de 24 horas. Arrancar productor
y revisar versiones/cuarentena. Nunca ejecutar ambas rutas a ciegas.

## 3. Estado y límites

Una instalación nueva arranca el consumidor después de Kafka y PostgreSQL;
puede arrancar antes o después del productor. El grupo nuevo usa
`auto_offset_reset=earliest`, por lo que procesa mensajes ya publicados. Un
grupo existente conserva su offset confirmado; el cambio de código **no**
rebobina ese grupo. La prueba local de arranque frío está en
`tests/cold_start_kafka.py` y se ejecuta con el topic de prueba:

```bash
docker compose run --rm --no-deps -v "$PWD/tests:/tests:ro" consumer python /tests/cold_start_kafka.py
```

La prueba crea un grupo nuevo, publica dos mensajes antes de iniciarlo y
comprueba que recibe ambos. No usa ni altera el grupo de producción.
