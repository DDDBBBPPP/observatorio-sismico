# Colab con el runtime privado de la EC2

El mismo cuaderno tiene dos recorridos. En el runtime normal de Colab lee la
última instantánea HTML pública y anuncia **«datos ya exportados; esta
ejecución no consulta PostgreSQL»**. Cuando Colab se conecta al Jupyter
privado de la EC2 mediante un túnel SSH desde tu PC, ejecuta las consultas
SQL reales como `observatorio_reader` y genera un HTML nuevo en la EC2.
Compartir el enlace de Colab **no** comparte el túnel, el token ni el acceso
a PostgreSQL. Otra persona podrá abrir el cuaderno y ejecutar la demostración
pública, pero necesitará su propio acceso autorizado a la EC2 para usar SQL.

## Preparar el laboratorio y la IP

1. Inicia Learner Lab y espera a que `bastion-sismico` figure como `running`.
2. Copia su **IP pública actual** de la consola. Puede cambiar en cada
   arranque. La AWS CLI local con credenciales temporales caducadas no puede
   descubrirla por ti.
3. En PowerShell, desde la raíz de este repositorio, ejecuta:

   ```powershell
   .\tools\connect-colab-runtime.ps1 -PublicIp IP_PUBLICA_ACTUAL
   ```

   El script localiza el PEM en
   `C:\Users\David\Desktop\clave\labsuser.pem`. Si lo has movido, usa
   `-PemPath RUTA_DEL_PEM`. Compara la huella ED25519 con la conocida antes de
   conectar; si cambia, se detiene. Comprueba que el puerto local está libre,
   lee el token privado de la EC2, copia **la URL completa con token solo al
   portapapeles** y abre un túnel a `127.0.0.1:8888`. Deja la ventana abierta.
   Si el puerto 8888 del PC está ocupado, usa `-LocalPort 18888`.

No pegues la URL con token en Git, mensajes o capturas. No hay que abrir los
puertos 8888 ni 5432 en el security group: ambos siguen privados. Cierra la
ventana de PowerShell para cerrar el túnel. Si se renueva el token de Jupyter,
cierra también el túnel anterior y vuelve a ejecutar el script para la
siguiente sesión; la URL privada anterior deja de servir.

## Ejecutar SQL desde la interfaz de Colab

1. Abre el [cuaderno en Colab](https://colab.research.google.com/github/DDDBBBPPP/observatorio-sismico/blob/main/analytics/notebooks/observatorio.ipynb).
2. En **Conectar**, elige **Conectar a un entorno de ejecución local** (el
   texto puede variar ligeramente). Pega la URL privada que el script copió
   al portapapeles y acepta el aviso de seguridad. Debes hacerlo desde el
   mismo PC donde corre el túnel. En Chrome, si Colab no alcanza `localhost`,
   abre los permisos del sitio de Colab y permite **Aplicaciones en el
   dispositivo**. Este ajuste permitió la conexión real del 7-12-2026.
3. Ejecuta las celdas en orden. La primera debe indicar `sql_ec2` y
   `observatorio_reader`. La celda «Consultas SQL» muestra `SQL_EVENTS` y
   `SQL_AGGREGATES`; la siguiente confirma `current_user` y recuentos por
   año. Si indica `demo_publica`, sigues en el runtime alojado de Colab.
4. La última celda exporta `observatorio-dashboard.html` en
   `/home/jovyan/work/` de la EC2. La fecha UTC visible en el HTML identifica
   la instantánea. Una ejecución nueva no cambia las cifras si el histórico
   consultado no ha cambiado. La celda muestra la ruta, fecha y tamaño, pero
   **no ofrece un enlace de descarga desde Colab**: una ruta `/files/...`
   abierta allí se resuelve en la página de Colab, no en Jupyter remoto.

El cuaderno también se abre directamente en JupyterLab privado en
`http://127.0.0.1:8888/lab/tree/observatorio.ipynb` con el túnel activo.
El navegador pedirá la URL privada con token que copió el script. En el
explorador de JupyterLab, busca `observatorio-dashboard.html` en `work`,
haz clic derecho y elige **Download**; abre el archivo descargado en Chrome.
También se puede copiar desde
`/home/ec2-user/observatorio-sismico/analytics/notebooks/observatorio-dashboard.html`
mediante `scp`. Es un volumen montado: la ruta `/home/jovyan/work/` está dentro
del contenedor. El fichero del clon local no se actualiza al ejecutar en EC2
hasta que se copia expresamente.

## Alcance de los datos

El dashboard consulta el histórico sísmico con corte **anterior al 1 de
diciembre de 2026 a las 00:00 UTC**. No consulta el flujo live de Kafka ni
se actualiza automáticamente. El HTML público sigue funcionando aunque
Learner Lab esté apagado, y solo cambia cuando se publica una nueva
exportación. El código SQL está en
[`analytics/notebooks/dashboard.py`](../analytics/notebooks/dashboard.py) y
sus consultas aparecen también al ejecutar el cuaderno en modo SQL.

La conexión a Colab mediante runtime local sigue la
[documentación oficial de Google Colab](https://research.google.com/colaboratory/local-runtimes.html).
