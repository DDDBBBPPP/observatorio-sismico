# Cobertura histórica del catálogo USGS

El cuadro de mando usa terremotos del catálogo mundial USGS con magnitud ≥4.
El corte de 2026 es el **1 de diciembre de 2026 a las 00:00 UTC**, exclusivo.
El corte delimita la hora de origen de cada evento. La consulta recupera la
versión preferida que USGS publicaba cuando se archivó el intervalo, que puede
ser posterior al corte. Los recuentos describen eventos del catálogo y la
cobertura depende de la red de observación y de los aportes regionales.

| Periodo UTC | Estimación de `/count` del 1 de diciembre de 2026 |
|---|---:|
| Año 2024 completo | 14.175 |
| Año 2025 completo | 18.302 |
| 2026 hasta el corte | 14.969 |
| Total inicial | 47.446 |

La catalogación y las revisiones pueden cambiar entre consultas. La fuente de
referencia para cada intervalo verificado es su respuesta archivada. [API del
catálogo USGS](https://earthquake.usgs.gov/fdsnws/event/1/)

## Partición, archivo y recuperación

- Partir por meses UTC y fijar los límites antes de descargar. Cada consulta
  usa el inicio inclusivo y el último milisegundo anterior al fin exclusivo.
  Subdividir con `/count` al llegar a 5.000, con margen respecto del máximo de
  20.000 de USGS. El plan de cada año debe ser continuo y conservar sus límites
  mensuales.
- Comparar el número de `features` con `/count` antes y después de descargar.
  Contrastar también `metadata.count` cuando aparezca. Verificar tipo,
  magnitud, tiempo, coordenadas y unicidad de `(event_id, updated)` de cada
  intervalo antes de sellarlo. Repetir un intervalo si el catálogo cambió.
- Conservar los bytes originales, comprimidos con gzip, y metadatos de
  consulta, ventana, tiempos y dos hashes SHA-256. Publicar cada conjunto
  mediante un renombrado atómico de directorio. La verificación y la
  reanudación vuelven a comprobar los hashes y el contenido.
- Priorizar los doce originales y el manifiesto local de 2025 si aparecen.
  Reconciliar cada original, la ventana y el índice de versiones del
  manifiesto antes de reutilizarlos. El recuento 18.302 publicado en el
  repositorio por sí solo sirve como referencia.
- Cargar cada intervalo en una transacción con su checkpoint y su relación de
  pares exactos. Separar el histórico en `analytics_history`, con una versión
  por `(event_id, updated)` y un estado actual por ID. El cuadro permite navegar
  un conjunto a la vez. Un evento puede estar presente tanto en la ventana
  live como en el catálogo histórico y el replay tiene su propia tabla.

## Recursos y sesión de AWS Academy

Medición inicial en EC2 del 1 de diciembre de 2026, 4,1 GB libres, 2.134 MiB
de memoria disponible y 14 MB de base de datos. Una consulta piloto de siete
días obtuvo 359 registros, 252.730 bytes originales y 27.565 bytes comprimidos.
La extrapolación lineal para 47.446 registros es de unos 33 MB de GeoJSON
original y 3,6 MB comprimidos. Se reservan de forma conservadora 0,5–1,0 GB para
la imagen analítica, originales, índices, WAL, exportación y espacio de trabajo.
Medir PostgreSQL y el disco tras la carga piloto antes de extrapolar costes o
duración de importación.

El temporizador real se consulta en el portal de Learner Lab. El proceso se
divide en tandas acotadas y genera checkpoints en PostgreSQL. Con una parada
normal del laboratorio, volver a iniciar la instancia, verificar su dirección
y el volumen montado, comparar hashes y reanudar únicamente intervalos
pendientes. Un intervalo interrumpido antes del commit SQL se vuelve a intentar
entero. Conservar una copia privada fuera del laboratorio antes de un reset o
de que venza el entorno. [Guía de Learner Lab de AWS
Academy](https://d1.awsstatic.com/AWS%20Academy%20Learner%20Lab%20Educator%20Guide.pdf#page=16)

## Comandos de archivo

Usar un directorio de datos privado e ignorado por Git. En los ejemplos,
`$archive` es esa ruta.

```bash
python3 tools/usgs_history.py plan "$archive" --years 2024 2026
python3 tools/usgs_history.py fetch "$archive" --years 2024 2026 --max-intervals 3
python3 tools/usgs_history.py verify "$archive" --years 2024 2026
python3 tools/usgs_history.py migrate-2025 "$archive" --manifest /ruta/2025-minmag4-earthquake-manifest.json
```

## Resultado verificado en EC2

El 1 de diciembre de 2026 se archivaron e importaron los 35 intervalos.
Cada par de PostgreSQL se reconcilió con su original y sus hashes. La copia
de 2025 del equipo anterior no estaba accesible en la sesión, por lo que se
creó una captura nueva de USGS. El acuerdo en el recuento no permite comparar
sus pares con la captura antigua.

| Año | Checkpoints | Pares de versión | IDs actuales |
|---|---:|---:|---:|
| 2024 | 12 | 14.175 | 14.175 |
| 2025 | 12 | 18.302 | 18.302 |
| 2026 hasta el corte | 11 | 14.969 | 14.969 |
| Total | 35 | 47.446 | 47.446 |

La repetición de la carga verificó los checkpoints existentes sin añadir
filas. El archivo comprimido ocupó 3,8 MB y el esquema histórico con sus
índices ocupó 18 MB. Tras construir Jupyter con Plotly quedaron 3,5 GB
libres en EC2. Una copia de los 35 intervalos y sus planes se verificó en el
PC fuera de Git para poder reconstruir el esquema si se pierde el laboratorio.
