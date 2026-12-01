# Cuadro de mando del catálogo en Jupyter

El cuaderno `analytics/notebooks/observatorio.ipynb` consulta directamente
`postgres:5432` con `observatorio_reader`. Permite explorar histórico, live
acumulado y replay por separado. El corte histórico exclusivo es el
**1 de diciembre de 2026 a las 00:00 UTC**. [Diseño y cobertura](COBERTURA-HISTORICA.md)

## Acceder por SSH

El perfil `analytics` deja Jupyter en `127.0.0.1:8888` de la EC2. Kafka y
PostgreSQL se comunican por la red de Compose. Usar la IP pública actual de
la instancia y la clave autorizada. En PowerShell del PC:

```powershell
$ssh = Join-Path $env:SystemRoot 'System32\OpenSSH\ssh.exe'
$pem = 'C:\ruta\labsuser.pem'
$ec2 = 'ec2-user@IP_ACTUAL'
& $ssh -i $pem -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes -o ExitOnForwardFailure=yes `
  -N -L '127.0.0.1:8888:127.0.0.1:8888' $ec2
```

Abrir [JupyterLab](http://127.0.0.1:8888/lab) y autenticarse con el token
privado. En esta EC2 el token está en
`~/.config/observatorio-analytics/jupyter-token`. Se puede obtener desde
otra sesión de PowerShell que tenga definidas las mismas variables:

```powershell
& $ssh -i $pem -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes `
  $ec2 'cat ~/.config/observatorio-analytics/jupyter-token' | Set-Clipboard
```

Abrir `observatorio.ipynb` y ejecutar todas las celdas. La consulta SQL usa una
instantánea de solo lectura y cada conjunto cuenta la última versión por ID de
su propia tabla. Las fechas de filtro de la interfaz se interpretan en UTC y
la fecha final incluye ese día. La profundidad usa kilómetros. Un filtro de
profundidad excluye valores ausentes y la mediana usa solo profundidades
conocidas. El mapa muestra hasta 6.500 puntos muestreados de forma
determinista. Los indicadores y los demás gráficos usan todas las filas
filtradas. Los datos describen el catálogo observado.

## Exportar HTML

Al ejecutar el cuaderno se genera `observatorio-dashboard.html` y aparece un
enlace para descargarlo. Contiene la fecha de generación, el corte, los datos
analíticos proyectados, los límites de Natural Earth y Plotly. Se puede abrir
localmente y utilizar los mismos filtros y el mapa sin conexión. Es una
instantánea de los datos del catálogo, sin credenciales de Jupyter ni
PostgreSQL. «Live al generar» muestra la ingesta acumulada al crear el
archivo. El HTML generado se excluye de Git.

## Operación en EC2

La EC2 usa archivos privados con permisos `0600`, fuera del clon, en
`~/.config/observatorio-analytics`. `reader.env` proporciona la credencial
del lector y `jupyter.compose.yaml` monta el token de solo lectura y configura
la comprobación de salud autenticada. El `.env` original de la EC2 sigue
aportando la configuración del proyecto. Invocar Compose desde el clon:

```bash
private="$HOME/.config/observatorio-analytics"
analytics() {
  env -u ANALYTICS_READONLY_PASSWORD -u OBSERVATORIO_JUPYTER_TOKEN_PATH docker compose \
    --env-file "$PWD/.env" --env-file "$private/reader.env" \
    -f "$PWD/compose.yaml" -f "$private/jupyter.compose.yaml" --profile analytics "$@"
}
analytics config --quiet
analytics build jupyter
analytics up -d --no-deps --no-build --pull never --wait jupyter
analytics exec -T jupyter jupyter nbconvert --to notebook --execute \
  /home/jovyan/work/observatorio.ipynb --output-dir=/tmp --output=observatorio-ejecutado \
  --ExecutePreprocessor.timeout=120
```

En una instalación nueva, ejecutar `analytics-init` antes de Jupyter para
crear el rol de lectura. El importador histórico concede `USAGE` y `SELECT`
en las relaciones analíticas previstas. Para cargar o reanudar, definir
`$archive` según [el procedimiento de cobertura](COBERTURA-HISTORICA.md):

```bash
history_sql() {
  docker compose run -T --rm --no-deps \
    -v "$PWD/tools:/operator/tools:ro" -v "$PWD/analytics/history.sql:/operator/analytics/history.sql:ro" \
    -v "$archive:/catalog:ro" consumer python -B /operator/tools/load_analytics_history.py "$1" /catalog "${@:2}"
}
history_sql load --years 2024 2025 2026 --max-intervals 4
history_sql verify --years 2024 2025 2026
```

## Abrir el cuaderno en Colab

El [enlace de Colab al cuaderno](https://colab.research.google.com/github/DDDBBBPPP/observatorio-sismico/blob/c331f4f648cd1048191ca6694e4a8108779d024e/analytics/notebooks/observatorio.ipynb)
abre el archivo desde GitHub. Colab arranca normalmente un runtime alojado
por Google. Abrir el enlace por sí solo no proporciona los módulos que
acompañan al cuaderno, la red privada de Compose ni acceso a PostgreSQL.
La primera celda del cuaderno muestra también este aviso.

Google documenta una opción de runtime local que usa un Jupyter propio
y permite alcanzar una máquina remota mediante un túnel SSH a loopback.
Podría ensayarse en una instancia de Jupyter separada, con token propio,
ficheros mínimos y WebSocket restringido al origen exacto
`https://colab.research.google.com`. El runtime ejecuta el código del
cuaderno en el servidor y Google indica que los resultados de las celdas
pueden guardarse en Drive por defecto. El Jupyter de EC2 se usa actualmente
desde su interfaz privada por SSH. La conexión de Colab al runtime de EC2
todavía requiere una prueba de compatibilidad y aislamiento de extremo a
extremo. [Runtimes locales de Colab](https://research.google.com/colaboratory/local-runtimes.html)

## Prueba visual reproducible

Con Node.js 22 o superior, Chromium y el HTML descargado, ejecutar:

```powershell
node tests/dashboard_visual.mjs $chrome $html $report
```

La prueba captura escritorio de 1.440 px y móvil de 390 px, verifica que no
haya desbordamiento horizontal, comprueba los filtros, el mes excluido por el
corte, el mapa y el estado vacío. Registra también si el HTML realiza alguna
solicitud HTTP externa.

La prueba del catálogo completo mostró 47.446 IDs en los dos tamaños. Pasaron
los filtros de periodo, magnitud, profundidad y país, el restablecimiento, el
cambio a live y el zoom del mapa. El HTML abrió sin errores de JavaScript y
con cero solicitudes HTTP externas. La prueba móvil usa emulación de Chromium.
