# Observatorio sísmico

**Panel público:** [Abrir panel](https://stellar-basbousa-cee41b.netlify.app/)

**Cuaderno en Colab:** [Abrir cuaderno](https://colab.research.google.com/github/DDDBBBPPP/observatorio-sismico/blob/main/analytics/notebooks/observatorio.ipynb)

El proyecto recoge terremotos comunicados por USGS, conserva el original y sus
revisiones, les asigna un país cuando un polígono lo permite y ofrece un panel
para explorar magnitud, profundidad, lugar y periodo. La comparación con 2025
sirve para describir registros con filtros equivalentes; los recuentos por país
no son una medida de riesgo sísmico ni de cobertura mundial uniforme.

## Vídeos

- [Explicación del proyecto](https://drive.google.com/file/d/1BxeGnGW96TmwLlfYy6Q2xF9xcdUc-sXO/view?usp=drive_link)
- [Demostración del observatorio](https://drive.google.com/file/d/1luSHvvdCsMak4LxWyrsa_XtR1_vEmL3Q/view?usp=drive_link)

## Recorrido de los datos

```text
USGS → productor Python → Kafka → consumidor Python → PostgreSQL
                                               ├→ Jupyter (SQL directo, perfil analytics)
                                               ↓
                                  FastAPI → Netlify (Angular + Leaflet)
                                               ↑
                                   Natural Earth (países)
```

| Servicio Compose | Función |
| --- | --- |
| `producer` | Consulta cada minuto el feed USGS y publica eventos nuevos o revisados. |
| `kafka` | Transporta mensajes live y replay en topics distintos. |
| `consumer` | Valida, versiona, asigna país y persiste; aparta mensajes defectuosos. |
| `postgres` | Guarda versiones, estado actual, originales, checkpoints y cuarentena. |
| `api` | Expone salud, eventos GeoJSON y estadísticas a la interfaz. |
| `analytics-init` / `jupyter` | Perfil opcional `analytics`: crea un lector SQL y ejecuta cuadernos contra `postgres:5432`. |

Angular se ejecuta aparte: localmente con `npm start` o publicado en Netlify.
El análisis nuevo se hace en Jupyter dentro de Compose y consulta PostgreSQL
directamente. Su cuadro de mando es independiente de Angular. Netlify sigue
siendo un cliente de FastAPI, pero el
despliegue publicado todavía apunta al túnel ngrok anterior, no a AWS.
El mapa usa Leaflet y el catálogo Natural Earth incluido en el repositorio.
El túnel ngrok publica **solo la API** por HTTPS; Kafka y PostgreSQL no se
exponen. Véanse el [modelo](docs/MODELO-DATOS.md), el
[SQL del esquema](consumer/src/migrations/001_ingestion_schema.sql) y el
[diccionario](docs/DICCIONARIO-DATOS.md).

El [cuaderno Jupyter](analytics/notebooks/observatorio.ipynb) consulta el
histórico en la EC2 como lector SQL.
El runtime normal de Colab solo muestra la última instantánea exportada.
Para ejecutar SQL desde su interfaz hace falta el [túnel al runtime privado](docs/COLAB-RUNTIME-EC2.md).
El [HTML público autónomo](https://atlas-sismico-historico-david-2026.springybunch6.chatgpt.site/)

El HTML público funciona con Learner Lab apagado y muestra su fecha UTC de generación.

## Tres conjuntos diferentes

- **Live:** `all_day.geojson` es una ventana móvil de 24 horas, consultada
  periódicamente. Una respuesta nueva puede traer eventos tardíos o revisiones.
- **Histórico:** instantánea del catálogo USGS de `[2025-01-01, 2026-01-01)`
  UTC, mundo, `type=earthquake`, magnitud ≥4. La copia documentada tiene
  **18.302 eventos**; otra descarga futura puede diferir.
- **Replay:** esta instalación reenvió realmente **diez eventos históricos**
  por Kafka a tablas separadas. REPRODUCCIÓN filtra dentro de esos diez;
  elegir otras fechas no inicia otro reenvío. Diez no es un límite de Kafka
  ni representa todo el histórico. Sus tiempos de ocurrencia son antiguos y
  no se suman al live.

`event_id` es la clave Kafka. PostgreSQL conserva una versión única por
`(event_id, updated)`; una revisión posterior sustituye el estado actual y un
duplicado o versión antigua no lo retrocede. Los mensajes irrecuperables van a
cuarentena para evitar un bucle de reinicio. Los originales y su procedencia
son verificables. «Sin país asignado» incluye mar y puntos fuera de los
polígonos simplificados; no equivale a evento inválido. Magnitud y profundidad
desconocidas permanecen como `null`/ND. Más detalle en
[calidad y análisis](docs/ANALISIS-CALIDAD.md).

## Arranque local en Windows

En una instalación nueva, el consumidor arranca después de Kafka y PostgreSQL
y lee desde el primer offset disponible si su grupo aún no tiene posición
confirmada. El productor puede publicar mientras termina de arrancar el
consumidor. Para diagnosticar un desfase en una instalación existente, consulte
[recuperación de EC2](docs/RECUPERACION-EC2.md) antes de tocar el estado del
productor o los offsets: este ajuste no rebobina un grupo ya confirmado.

Requisitos: Git, Docker Desktop con motor Linux y Compose v2, PowerShell,
Python 3.12+ y Node.js 22.12+ con npm. Para instalar esta versión del proyecto:

```powershell
git clone https://github.com/DDDBBBPPP/observatorio-sismico.git
Set-Location observatorio-sismico
Copy-Item .env.example .env
notepad .env
docker compose config --quiet
docker compose up --build -d
docker compose ps
Invoke-RestMethod http://127.0.0.1:8000/api/salud
```

Cambie en `.env` la contraseña de desarrollo y añada a `CORS_ORIGINS` los
orígenes desde los que abrirá el panel. No publique `.env` ni el token ngrok.
Espere a que **los cinco servicios base** aparezcan `healthy` en `docker compose ps`.
La API local está en http://127.0.0.1:8000/docs y su salud en
http://127.0.0.1:8000/api/salud. Los volúmenes de Kafka y PostgreSQL conservan
los datos entre reinicios; no use `docker compose down -v` para esta instalación.

Compose inicia automáticamente **live**. **No descarga ni carga el histórico
2025**. Una instalación limpia necesita esa operación separada para mostrar
la comparación histórica o ejecutar replay. Los comandos y checkpoints están
en la [guía de instalación](docs/GUIA-INSTALACION.md); no repita esa carga en
una instalación que ya tenga el histórico.

Para abrir el panel local sin túnel, ajuste la URL de la API en el archivo de
configuración público y arranque Angular en otra consola:

```powershell
$configPath = (Resolve-Path frontend/public/config.json).Path
$cfg = Get-Content $configPath -Raw | ConvertFrom-Json
$cfg.apiUrl = 'http://127.0.0.1:8000'
[System.IO.File]::WriteAllText($configPath, ($cfg | ConvertTo-Json -Depth 10), [System.Text.UTF8Encoding]::new($false))
Set-Location frontend
npm ci
npm start -- --host 127.0.0.1 --poll 2000
```

Abra http://127.0.0.1:4200/. Restablezca una URL HTTPS de túnel en
`frontend/public/config.json` antes de compilar para Netlify. El panel ofrece
la vista inicial **«Comparación mundial · magnitud ≥4»** y la exploración
**«Todos los registros comunicados por USGS»**; los filtros aplicados y la
ventana UTC aparecen explícitos. Mapa, gráficos y tabla usan los mismos filtros.

## Publicación desde otra instalación

Esta sección describe la publicación **local anterior** mediante ngrok. La
migración de la API y Netlify a AWS está pendiente; consulte
[despliegue EC2 y Jupyter](docs/EC2-ANALYTICS.md).

Inicie `ngrok http 8000` con su cuenta configurada **localmente** y copie la
URL HTTPS que entregue. Compruebe `https://SU-TUNEL/api/salud`. Ponga esa URL
base, sin `/api`, en `frontend/public/config.json` como `apiUrl`; conserve
`mode: "api"` y `skipNgrokWarning: true`. Añada el origen exacto de su sitio
Netlify a `CORS_ORIGINS` en `.env` y aplique el cambio recreando solo la API.
Desde `frontend/`, ejecute `npm run build` y publique
`frontend/dist/observatorio/browser` en Netlify. Los pasos y una comprobación
de CORS figuran en la [guía de instalación](docs/GUIA-INSTALACION.md).

La web **permanece servida por Netlify** aunque se apague el equipo, pero los
datos de la API requieren PC, Docker y túnel activos. Una compilación local no
actualiza automáticamente la web pública: hay que publicar el build nuevo.

## Pruebas y evidencias

Con los servicios sanos y el histórico preparado, desde la raíz:

```powershell
python tools/run_checks.py
docker compose config --quiet
```

`run_checks.py` limita la duración de cada prueba e incluye contrato API,
filtros, SQL, componente Angular, build e integración Kafka. Su prueba de
integración interrumpe el consumidor: **no la ejecute durante una medición de
disponibilidad**. Las pruebas y observaciones están en
[aceptación](docs/ACEPTACION.md).

- [Calidad, transformaciones y tres conclusiones](docs/ANALISIS-CALIDAD.md)
- [Modelo de datos](docs/MODELO-DATOS.md) y [diccionario](docs/DICCIONARIO-DATOS.md)
- [Complejidad y costes](docs/ANALISIS-COMPLEJIDAD-COSTES.md)
- [Resultados y pruebas de aceptación](docs/ACEPTACION.md)
- [Capturas y manifiesto UTC](evidence/002-ingesta-usgs-persistencia/visual-depth-night-20261118/manifest.json)
- [Guion de defensa](docs/GUIA-DEFENSA.md)
- [Fuentes y licencias](FUENTES-Y-LICENCIAS.md)

## Prueba de funcionamiento durante 24 horas

Del 18 al 19 de noviembre de 2026, un monitor local registró una muestra cada
cinco minutos durante 24 horas. Obtuvo las 289 muestras previstas: los cinco
servicios aparecieron saludables en todas ellas, sin errores de muestra ni
huecos superiores a 450 segundos. La última consulta correcta a USGS tuvo una
antigüedad máxima de 79,6 segundos y el lag Kafka medido fue de 0 mensajes.
El contador acumulado de errores de consulta permaneció estable durante la
prueba.

El [registro íntegro de las 289 muestras](evidence/002-ingesta-usgs-persistencia/monitor-entrega-20261118.jsonl)
y el [análisis de la prueba](docs/ACEPTACION.md#medición-local-de-24-horas-completada--19-11-2026)
permiten revisar el periodo, los resultados y el SHA-256 del archivo. La
medición se hizo en el equipo local cada cinco minutos; no mide los segundos
entre muestras ni la disponibilidad continua de la web pública y el túnel.
