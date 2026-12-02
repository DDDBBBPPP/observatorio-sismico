-- Run against the maintenance database as the existing PostgreSQL owner.
-- The psql variable metabase_password is provided on stdin by prepare.sh.
SELECT format(
    'CREATE ROLE metabase_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION PASSWORD %L',
    :'metabase_password'
)
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'metabase_app')
\gexec

SELECT format(
    'ALTER ROLE metabase_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION PASSWORD %L',
    :'metabase_password'
)
\gexec

SELECT 'CREATE DATABASE metabase_app OWNER metabase_app ENCODING ''UTF8'''
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'metabase_app')
\gexec

ALTER DATABASE metabase_app OWNER TO metabase_app;
REVOKE ALL ON DATABASE metabase_app FROM PUBLIC;
GRANT CONNECT, CREATE, TEMPORARY ON DATABASE metabase_app TO metabase_app;
