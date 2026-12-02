#!/usr/bin/env bash
set -euo pipefail
umask 077

repo_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$repo_dir"
secret_dir="$repo_dir/.secrets"
mkdir -p "$secret_dir"
chmod 700 "$secret_dir"
if [[ ! -s "$secret_dir/metabase_app_password" ]]; then
  python3 -c 'import secrets; print(secrets.token_hex(32))' > "$secret_dir/metabase_app_password"
fi
if [[ ! -s "$secret_dir/metabase.env" ]]; then
  printf 'MB_ENCRYPTION_SECRET_KEY=%s\n' "$(python3 -c 'import secrets; print(secrets.token_hex(32))')" > "$secret_dir/metabase.env"
fi
if ! grep -q '^MB_SESSION_SECRET_KEY=' "$secret_dir/metabase.env"; then
  printf 'MB_SESSION_SECRET_KEY=%s\n' "$(python3 -c 'import secrets; print(secrets.token_hex(32))')" >> "$secret_dir/metabase.env"
fi
chmod 600 "$secret_dir/metabase_app_password" "$secret_dir/metabase.env"
if ! command -v setfacl > /dev/null; then
  echo 'Se necesita setfacl para dar acceso al UID 2000 de Metabase sin abrir el secreto a otros usuarios.' >&2
  exit 1
fi
setfacl -m u:2000:r "$secret_dir/metabase_app_password"

pg_container=$(docker compose ps -q postgres)
if [[ -z "$pg_container" ]]; then
  echo 'PostgreSQL debe estar ya iniciado; este script no arranca servicios base.' >&2
  exit 1
fi

pg_user=$(docker exec "$pg_container" printenv POSTGRES_USER)
pg_db=$(docker exec "$pg_container" printenv POSTGRES_DB)
backup_dir=/home/ec2-user/observatorio-backups
mkdir -p "$backup_dir"
chmod 700 "$backup_dir"
backup_run=$(mktemp -d "$backup_dir/pre-metabase-XXXXXXXX")
docker exec "$pg_container" pg_dump -U "$pg_user" -d "$pg_db" -Fc > "$backup_run/observatorio.dump"
docker exec -i "$pg_container" pg_restore -l < "$backup_run/observatorio.dump" > /dev/null
docker exec "$pg_container" pg_dumpall -U "$pg_user" --globals-only > "$backup_run/globals.sql"
if [[ $(docker exec "$pg_container" psql -U "$pg_user" -d postgres -Atc "SELECT 1 FROM pg_database WHERE datname='metabase_app'") == 1 ]]; then
  docker exec "$pg_container" pg_dump -U "$pg_user" -d metabase_app -Fc > "$backup_run/metabase_app.dump"
  docker exec -i "$pg_container" pg_restore -l < "$backup_run/metabase_app.dump" > /dev/null
fi
echo "Respaldo previo: $backup_run (base, roles y app previa si existía)"

{
  printf '\\set metabase_password %s\n' "$(cat "$secret_dir/metabase_app_password")"
  cat bi/prepare-app.sql
} | docker exec -i "$pg_container" psql -X -q -v ON_ERROR_STOP=1 -U "$pg_user" -d postgres
docker exec -i "$pg_container" psql -X -q -v ON_ERROR_STOP=1 -U "$pg_user" -d "$pg_db" < bi/sources.sql

echo 'Base, rol y vistas bi preparados; los secretos permanecen fuera de Git.'
