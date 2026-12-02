# Metabase privado en Learner Lab

Metabase funciona como servicio opcional del perfil `bi`. La interfaz escucha
solo en `127.0.0.1:3000` de la EC2 y se abre desde el PC por un túnel SSH.
No se ha creado ninguna cuenta administradora ni ningún gráfico.

## Qué guarda cada base

- `metabase_app`, con rol propio `metabase_app`, conserva cuentas, preguntas,
  colecciones y dashboards en el volumen PostgreSQL existente. Este rol no
  sirve para analizar terremotos.
- `observatorio`, con `observatorio_reader`, es la conexión de análisis.
  El lector tiene transacciones de solo lectura y solo debe sincronizar el
  esquema `bi` en Metabase.
- `bi.historico` contiene los eventos M ≥ 4 de 2024 y 2025 completos y de
  2026 antes del 1 de diciembre a las 00:00 UTC. Son las últimas versiones
  por ID, con el mismo corte del dashboard Jupyter.
- `bi.live` contiene las versiones vigentes del flujo live real.
- `bi.replay` contiene las versiones vigentes del replay real. Puede estar
  vacía cuando no se ha ejecutado una reproducción.

Las tres vistas tienen `id` único y `fecha_utc` de tipo PostgreSQL
`timestamp with time zone`. Metabase usa UTC para la JVM y los informes.
`profundidad_km` puede ser nula; las preguntas deberán tratarla como
«sin dato», no como cero. Las vistas están definidas en
[`bi/sources.sql`](../bi/sources.sql).

## Preparación y arranque en la EC2

Tras iniciar Learner Lab, confirmar la IP pública actual y acceder por SSH:

```bash
cd /home/ec2-user/observatorio-sismico
git pull --ff-only
bash bi/prepare.sh
docker compose --profile bi up -d --no-deps metabase
docker compose --profile bi ps
```

`prepare.sh` crea la contraseña de aplicación y las claves de cifrado y sesión
de Metabase en `.secrets/` con permisos
restringidos y fuera de Git. Da acceso al archivo de contraseña solo al
usuario de la EC2 y al UID 2000 con el que Metabase ejecuta Java. Antes de
cambiar roles, base o vistas crea un
respaldo de `observatorio` y de los roles en
`/home/ec2-user/observatorio-backups/`; si `metabase_app` ya existe, también
la respalda. Repetir el script conserva los secretos y aplica el SQL de forma
idempotente. `up --no-deps metabase` no recrea PostgreSQL ni los otros cinco
servicios base. El perfil `bi` no participa en el `docker compose up` normal.
El primer arranque aplica las migraciones de `metabase_app` y puede tardar
varios minutos en esta EC2 de dos vCPU. Esperar a que `docker compose
--profile bi ps` muestre `healthy` y que `/api/health` responda antes de
interpretar la pantalla inicial; un estado `unhealthy` durante la migración
no confirma por sí solo un fallo definitivo.

## Túnel desde PowerShell

IP observada el 2 de diciembre de 2026: `54.163.63.231`. Puede cambiar tras
apagar el laboratorio; verificarla de nuevo antes de conectar. La huella
ED25519 esperada de esta instancia es
`SHA256:aUqh7w/+wCmuk1RrtOdHhpPkaPt35yqRnWp+YKChUZs`; si cambia, detenerse.
El archivo de hosts conocidos usado abajo ya contiene la IP actual en este
PC. Con el PEM existente y esa huella verificada:

```powershell
$ipPublica = '54.163.63.231' # Sustituir por la IP actual tras cada arranque.
ssh.exe -N -L 127.0.0.1:3000:127.0.0.1:3000 `
  -i 'C:\Users\David\Desktop\clave\labsuser.pem' `
  -o IdentitiesOnly=yes -o ExitOnForwardFailure=yes `
  -o StrictHostKeyChecking=yes `
  -o UserKnownHostsFile="$env:TEMP\observatorio-ec2-known_hosts" `
  "ec2-user@$ipPublica"
```

Dejar esa ventana abierta y visitar <http://127.0.0.1:3000/setup/>. El puerto
3000 no debe abrirse en el security group. No se publica PostgreSQL.

## Configuración inicial que hará David

1. En «Let's get started», elegir el idioma y continuar. En la pantalla de
   cuenta: **nombre**, **apellidos**, **correo** y **contraseña nueva** son los
   datos de David. La primera cuenta será administradora. No enviar la
   contraseña a nadie.
2. Elegir el propósito de uso que corresponda. En «Add your data» seleccionar
   **PostgreSQL**. Si se omite este paso, se puede añadir luego en
   **Admin → Databases → Add a database**.
3. Rellenar la conexión de análisis: **Display name** =
   `Observatorio sísmico · BI`; **Host** = `postgres` (nombre interno de
   Compose, nunca la IP pública); **Port** = `5432`; **Database name** =
   `observatorio`; **Username** = `observatorio_reader`; **Password** = el
   valor existente de `ANALYTICS_READONLY_PASSWORD` en el `.env` privado de
   la EC2. **Schemas** = «Only these…» → `bi`. No usar el rol administrador
   de PostgreSQL ni `metabase_app` para esta conexión.
4. Guardar y esperar la sincronización. En el explorador de datos, abrir el
   esquema `bi` y comprobar las tres vistas anteriores. Para los KPI y
   gráficos, acordar primero definiciones y denominadores con David.

No se puede entrar al puerto 3000 con `IP_PUBLICA:3000`; la ruta prevista es
el túnel. Las cuentas y las conexiones que se guarden en Metabase persisten
en `metabase_app` cuando se apaga el laboratorio, porque la base reside en el
volumen PostgreSQL ya existente.
