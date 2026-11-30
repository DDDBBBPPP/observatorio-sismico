-- Executed by analytics-init as the database owner after consumer creates tables.
SELECT format(
    'CREATE ROLE observatorio_reader LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION PASSWORD %L',
    :'reader_password'
)
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'observatorio_reader')
\gexec

SELECT format(
    'ALTER ROLE observatorio_reader LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION PASSWORD %L',
    :'reader_password'
)
\gexec

ALTER ROLE observatorio_reader SET default_transaction_read_only = on;
ALTER ROLE observatorio_reader SET statement_timeout = '30s';
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON SCHEMA public FROM observatorio_reader;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM observatorio_reader;
SELECT format('REVOKE CREATE, TEMPORARY ON DATABASE %I FROM PUBLIC', current_database())
\gexec
SELECT format('GRANT CONNECT ON DATABASE %I TO observatorio_reader', current_database())
\gexec
GRANT USAGE ON SCHEMA public TO observatorio_reader;
GRANT SELECT ON event_current, event_version, replay_event_current,
    replay_event_version, ingestion_run TO observatorio_reader;
