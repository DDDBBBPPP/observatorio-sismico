# Atlas sísmico en Jupyter

El cuaderno [`analytics/notebooks/observatorio.ipynb`](../analytics/notebooks/observatorio.ipynb)
consulta PostgreSQL directamente como `observatorio_reader` **en el runtime Jupyter privado de EC2**
y exporta un HTML autónomo, independiente de Angular y de los servicios web.
En Colab muestra una demostración de la última exportación pública. La fecha
UTC visible en el HTML identifica la ejecución de la que proceden sus datos.

## Dos modos del cuaderno

La primera celda de código detecta el entorno y anuncia el modo **antes de
importar SQLAlchemy o `dashboard.py`**:

- **Jupyter privado de EC2, desde JupyterLab o desde Colab conectado al runtime remoto:** al encontrar `PGHOST=postgres` y
  `PGUSER=observatorio_reader`, muestra las consultas SQL de
  [`dashboard.py`](../analytics/notebooks/dashboard.py), las ejecuta en una
  transacción de solo lectura y exporta un HTML nuevo.
- **Colab normal u otro entorno sin ese lector privado:** ejecuta una
  **demostración con datos ya exportados; esta ejecución no consulta
  PostgreSQL**. Lee los agregados del HTML público y muestra una tabla y un
  enlace al dashboard. Si el sitio está temporalmente inaccesible, conserva
  el enlace y explica el límite sin fallar por módulos ausentes. No instala
  paquetes ni pide credenciales.

En Colab normal **no se puede ejecutar el modo SQL contra la EC2**. Para usar
el runtime privado desde tu PC, sigue la [guía del túnel SSH y Colab](COLAB-RUNTIME-EC2.md).
El enlace compartido al cuaderno no concede acceso a ese runtime; la tabla
del Colab alojado procede del HTML público, no de una consulta nueva.

El dashboard **solo consulta el histórico** con corte anterior al 1 de
diciembre de 2026 a las 00:00 UTC. No se actualiza automáticamente con el
flujo live de Kafka. Una nueva ejecución cambia la fecha UTC; sus cifras solo
cambian si ha cambiado el conjunto histórico consultado.

## Qué consulta y cómo genera el HTML

En el modo EC2, la celda «Consultas SQL» muestra `SQL_EVENTS`,
`SQL_AGGREGATES` y los límites UTC en milisegundos. La celda siguiente
ejecuta ambas consultas en la **misma transacción PostgreSQL de solo lectura
y aislamiento repetible**. Comprueba
`current_user = observatorio_reader` antes de leer.
La conexión usa SQLAlchemy con `postgresql+psycopg2`, toma host, puerto, base,
usuario y contraseña de `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER` y
`PGPASSWORD`, y libera conexión y engine al terminar.

- `SQL_EVENTS` parte de `analytics_history.event_current`, que conserva la última
  versión por ID. Une su par `(event_id, updated)` con el GeoJSON USGS auténtico
  de `analytics_history.event_original`, extrae longitud y latitud del JSON
  **en PostgreSQL** y cruza `reference.country` mediante `LEFT JOIN`. Los
  eventos sin país permanecen en el resultado.
- `SQL_AGGREGATES` calcula en PostgreSQL los cuatro KPI y los intervalos de
  magnitud y profundidad con **todos** los registros del periodo. Calcula
  también el total de enero–noviembre de 2025 para comparar con 2026.
- 2024 y 2025 son años completos. 2026 termina **antes** del 1 de diciembre
  de 2026 a las 00:00 UTC. Solo se incluyen terremotos M ≥4.
- `build_snapshot` impide exportar si las categorías no suman los totales o
  si el número de filas extraídas difiere de los agregados SQL. La profundidad
  nula tiene una categoría propia; la mediana usa las profundidades conocidas.
- El mapa usa hasta **360 posiciones reales por año**, seleccionadas por el
  menor SHA-256 del ID. El criterio es determinista e independiente de la
  posición; muestra lugares, **no la densidad exacta** del catálogo. La
  diferencia entre muestra del mapa y total de KPI/barras aparece junto al
  mapa. Tamaño codifica magnitud; color codifica profundidad.

La última celda incrusta estos resultados y los límites de Natural Earth en
`analytics/notebooks/observatorio-dashboard.html`. Incluye CSS y JavaScript,
sin peticiones externas. La exportación reemplaza el archivo de forma atómica
solo después de construirlo. Si PostgreSQL está apagado, el cuaderno falla y
el último HTML exportado permanece como instantánea anterior; su fecha UTC
continúa visible. El archivo generado está excluido de Git.

## Arrancar Learner Lab y abrir Jupyter

1. Iniciar **Learner Lab** y esperar a que el laboratorio esté listo.
2. En la consola EC2, comprobar que `bastion-sismico` figura como **running**
   y copiar su **IP pública actual**. Puede cambiar cada vez que se inicia.
3. Confirmar la huella ED25519 esperada de la instancia antes de conectar:
   `SHA256:aUqh7w/+wCmuk1RrtOdHhpPkaPt35yqRnWp+YKChUZs`. Si difiere,
   detenerse y revisar la instancia.
4. Abrir el túnel SSH a la IP recién comprobada, manteniendo la ventana de
   PowerShell abierta mientras se usa Jupyter.

En la comprobación del **1 de diciembre de 2026**, la IP observada fue
`54.237.214.108`; el servicio SSH presentó la huella indicada. Esta IP es
solo el dato de aquella sesión, no una dirección permanente.

Jupyter escucha solo en `127.0.0.1:8888` de la EC2. Desde PowerShell, con la
IP pública **actual** de la instancia y el PEM autorizado:

```powershell
$ssh = Join-Path $env:SystemRoot 'System32\OpenSSH\ssh.exe'
$sshKeyscan = Join-Path $env:SystemRoot 'System32\OpenSSH\ssh-keyscan.exe'
$sshKeygen = Join-Path $env:SystemRoot 'System32\OpenSSH\ssh-keygen.exe'
$pem = 'C:\Users\David\Desktop\clave\labsuser.pem'
$ip = 'IP_ACTUAL'
$ec2 = "ec2-user@$ip"
$scan = & $sshKeyscan -T 8 -t ed25519 $ip 2>$null
if (-not $scan) { throw 'SSH no responde en la IP comprobada' }
$fingerprint = $scan | & $sshKeygen -lf -
$expected = 'SHA256:aUqh7w/+wCmuk1RrtOdHhpPkaPt35yqRnWp+YKChUZs'
if ($fingerprint -notlike "*$expected*") { throw 'La huella SSH ha cambiado' }
$known = Join-Path $env:TEMP 'observatorio-ec2-known_hosts'
Set-Content -LiteralPath $known -Value $scan -Encoding ascii
& $ssh -i $pem -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes `
  -o "UserKnownHostsFile=$known" `
  -o ExitOnForwardFailure=yes -N -L '127.0.0.1:8888:127.0.0.1:8888' $ec2
```

En **otra** ventana de PowerShell, repetir las definiciones de `$ssh`, `$pem`,
`$ip`, `$ec2` y `$known` de arriba, y copiar el token al portapapeles sin
mostrarlo:

```powershell
& $ssh -i $pem -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes `
  -o "UserKnownHostsFile=$known" `
  $ec2 'cat ~/.config/observatorio-analytics/jupyter-token' | Set-Clipboard
```

Abrir <http://127.0.0.1:8888/lab/tree/observatorio.ipynb>, autenticarse con
el token privado y abrir `observatorio.ipynb`. Ejecutar todas las celdas. La
celda de exportación muestra la ruta del HTML, su fecha y su tamaño. En Colab con runtime
remoto, abre JupyterLab por el túnel y descárgalo desde su explorador: el
enlace `/files/...` de Colab no funciona. El archivo de la EC2 está
en `/home/ec2-user/observatorio-sismico/analytics/notebooks/observatorio-dashboard.html`.
También puede copiarse con `scp` al PC para abrirlo sin Jupyter ni conexión.
En este clon, la ruta es `C:\Users\David\Desktop\observatorio-sismico\analytics\notebooks\observatorio-dashboard.html`.

El cuaderno editable ya está en el clon en
`C:\Users\David\Desktop\observatorio-sismico\analytics\notebooks\observatorio.ipynb`.
Puede abrirse como archivo en VS Code o Jupyter para leer su código. Para
**ejecutarlo contra PostgreSQL**, usar el Jupyter privado de la EC2.

El token no se guarda en Git. En la EC2 permanece en
`~/.config/observatorio-analytics/jupyter-token`; no debe pegarse en informes
ni abrir Jupyter o PostgreSQL a Internet.

## Acceso del profesor

- [Cuaderno en GitHub](https://github.com/DDDBBBPPP/observatorio-sismico/blob/main/analytics/notebooks/observatorio.ipynb): muestra el código y las consultas.
- [Abrir cuaderno en Colab](https://colab.research.google.com/github/DDDBBBPPP/observatorio-sismico/blob/main/analytics/notebooks/observatorio.ipynb): el runtime normal muestra solo la instantánea pública. Con el túnel y el runtime remoto, ejecuta SQL en la EC2. [Pasos](COLAB-RUNTIME-EC2.md).

- [HTML público autónomo](https://atlas-sismico-historico-david-2026.springybunch6.chatgpt.site/): funciona aunque Learner Lab esté apagado. Es un sitio estático separado de Angular. Su fecha UTC indica la instantánea y no un flujo en directo.

El HTML público se actualiza **solo al publicar una nueva exportación** del
cuaderno. Ejecutar el cuaderno en la EC2 no actualiza por sí solo esta URL.

## Verificación de la integración

El 1 de diciembre de 2026 se ejecutó el cuaderno en la EC2 como
`observatorio_reader`. La instantánea de entrega quedó fechada **22:54:48 UTC** y produjo
14.175, 18.302 y 14.969 IDs para 2024, 2025 y enero–noviembre de 2026.
La referencia SQL enero–noviembre de 2025 fue **17.025**. Las categorías de
magnitud y profundidad sumaron el total de cada periodo; hubo **0**
profundidades nulas en los tres años. La muestra contiene 360 posiciones
reales por año. La salida completa del cuaderno ejecutado se conservó en
`/tmp/observatorio-entrega-ejecutado.ipynb` dentro del contenedor Jupyter
durante la verificación. El SHA-256 del HTML exportado y descargado fue
`856a499ec4fc83ededd2ee77b104f156faaee6ed805eeaa895aa02fcef31b1db`.
El JSON publicado en la URL pública coincidió con el de esa exportación.

Después de la ejecución se observaron **35 checkpoints**, **47.446 IDs
históricos**, **719 IDs live** y los seis servicios sanos. El live varía de
forma independiente; no forma parte del HTML histórico.

Comprobaciones locales antes de desplegar:

```powershell
python -m py_compile analytics/notebooks/dashboard.py tests/dashboard_e_snapshot.py
node --check analytics/notebooks/dashboard.js
python tests/observatorio_colab_mode.py
python tests/dashboard_e_snapshot.py "$env:TEMP\observatorio-e-fixture.html"
node tests/dashboard_e_visual.mjs "$env:TEMP\observatorio-e-fixture.html" "$env:TEMP\observatorio-e-visual"
```

Después de descargar el HTML real:

```powershell
node tests/dashboard_e_visual.mjs analytics/notebooks/observatorio-dashboard.html docs/capturas
node tests/dashboard_e_visual.mjs 'https://atlas-sismico-historico-david-2026.springybunch6.chatgpt.site/' "$env:TEMP\atlas-sismico-publico"
```

Esta prueba abre Chrome a 1440, 850 y 390 px, guarda capturas completas y
comprueba selector con teclado, comparación, barras, tooltip, zoom, ampliación,
Escape, retorno de foco, ausencia de desbordamiento horizontal, errores de
JavaScript y peticiones externas. El HTML real tuvo **0** peticiones externas.
Se permite desplazamiento vertical para conservar las barras legibles.
La URL pública se verificó con HTTP anónimo y Chrome en incógnito, también a
390 px; respondió sin inicio de sesión y sin peticiones a otros dominios.
