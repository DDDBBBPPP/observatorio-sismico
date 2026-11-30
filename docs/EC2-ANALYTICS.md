# Jupyter y pasos de la EC2

**Estado de este documento:** preparado en Git y probado con Docker local;
no ejecutado en AWS. La instancia `i-05ab4a99cdb9174b7` puede cambiar de IP
al reiniciar Learner Lab. El historial local de 18.302 eventos de 2025 no
implica que exista en los volúmenes de EC2. Netlify sigue configurado con el
túnel ngrok anterior hasta que se verifique y cambie su despliegue.

## Orden antes de iniciar Jupyter en EC2

1. Revisar `docker compose ps`, `state.json`, offsets, logs y recuentos según
   [recuperación de ingesta](RECUPERACION-EC2.md). Recuperar solo con evidencia
   de la ruta adecuada. Confirmar que live avanza y que el consumidor no deja
   lag persistente.
2. Actualizar la rama que contiene ambos commits. Revisar `df -h /` y
   `docker system df` antes de construir: el volumen raíz tiene 8 GB. No
   borrar volúmenes; ampliar el disco si el espacio libre no basta. Mantener
   Kafka, PostgreSQL y Jupyter sin reglas de entrada públicas.
3. Añadir a `.env` **privado** una contraseña nueva y distinta:
   `ANALYTICS_READONLY_PASSWORD=...`. No pegarla en terminales compartidas,
   tickets o Git. Validar `docker compose --profile analytics config --quiet`.
4. Construir y arrancar el perfil una vez estable la ingesta:

```bash
docker compose --profile analytics up -d --build jupyter
docker compose --profile analytics ps
docker compose --profile analytics logs --tail 30 analytics-init
docker compose run --rm --no-deps -v "$PWD/tests:/tests:ro" jupyter python /tests/analytics_reader.py
docker compose exec -T jupyter jupyter nbconvert --to notebook --execute /home/jovyan/work/observatorio.ipynb --output /tmp/observatorio-ejecutado.ipynb --ExecutePreprocessor.timeout=120
```

`analytics-init` espera al consumidor, crea o actualiza
`observatorio_reader`, revoca escritura/temporales y concede `SELECT` solo
sobre `event_current`, `event_version`, `replay_event_current`,
`replay_event_version` e `ingestion_run`. Jupyter recibe solo esa credencial,
usa `postgres:5432` y tiene un límite de memoria de 1 GB. El puerto 8888 se
publica únicamente en `127.0.0.1` de la EC2. El cuaderno inicial está en
`analytics/notebooks/observatorio.ipynb`; los cambios se guardan en el
repositorio, por lo que conviene crear otro cuaderno para exploraciones.

Para uso privado provisional, abrir un túnel SSH desde el equipo autorizado
(`IP_ACTUAL` y la clave correspondiente deben verificarse):

```bash
ssh -L 8888:127.0.0.1:8888 ec2-user@IP_ACTUAL
```

Abrir `http://127.0.0.1:8888/lab` localmente. Jupyter exige su token de
sesión, obtenido en los logs **privados** de `docker compose --profile
analytics logs jupyter`. No publicar ese token. El túnel SSH cifra el tránsito,
pero **no es un endpoint HTTPS de Jupyter**. Para usuarios externos aún hace
falta una solución HTTPS autenticada con DNS/certificado y proxy, revisando
Security Group, acceso y recursos antes de publicarla. No abrir el puerto
8888 al Internet.

## Dependencias posteriores

1. Tras estabilizar live y verificar la base, decidir si migrar los originales
   y datos históricos anteriores o descargar de nuevo 2025. Si se descarga,
   revisar el manifiesto y procesar una sola vez con los checkpoints de
   [instalación](GUIA-INSTALACION.md). Comparar el nuevo total con el
   manifiesto; 18.302 es una instantánea anterior, no una meta fija.
2. Tras disponer de históricos, volver a ejecutar el cuaderno y comprobar que
   separa live, histórico y replay, excluye sintéticos y muestra versiones e
   IDs distintos. El replay no aparece por cargar históricos: requiere
   publicación separada y comprobación.
3. Proporcionar acceso HTTPS autenticado a Jupyter con una revisión de
   capacidad de la EC2. Mantener PostgreSQL y Kafka internos.
4. Publicar la API en AWS mediante HTTPS y un endpoint estable, configurar los
   orígenes exactos de Netlify en `CORS_ORIGINS`, comprobar salud, GET y
   preflight desde esos orígenes, y solo entonces cambiar `config.json` de
   Netlify y desplegar. Verificar desde el navegador publicado que los datos
   llegan a la API de AWS. Hasta ese último paso, Netlify usa ngrok.
