-- Readable, separate Metabase sources. Event timestamps are UTC-aware.
-- Historical cut matches the independent Jupyter dashboard (M >= 4).
CREATE SCHEMA IF NOT EXISTS bi;

CREATE OR REPLACE VIEW bi.historico AS
SELECT event_id AS id,
       to_timestamp(event_time / 1000.0) AS fecha_utc,
       to_timestamp(updated / 1000.0) AS actualizado_utc,
       mag AS magnitud,
       depth_km AS profundidad_km,
       longitude AS longitud,
       latitude AS latitud,
       country_id AS pais_id,
       country_name AS pais
FROM analytics_history.event_current
WHERE event_time >= (extract(epoch FROM timestamptz '2024-01-01 00:00:00+00') * 1000)::bigint
  AND event_time < (extract(epoch FROM timestamptz '2026-12-01 00:00:00+00') * 1000)::bigint
  AND mag >= 4;

CREATE OR REPLACE VIEW bi.live AS
SELECT c.event_id AS id,
       to_timestamp(c.event_time / 1000.0) AS fecha_utc,
       to_timestamp(c.current_updated / 1000.0) AS actualizado_utc,
       v.ingested_at AS ingresado_utc,
       c.mag AS magnitud,
       c.depth_km AS profundidad_km,
       c.longitude AS longitud,
       c.latitude AS latitud,
       c.country_id AS pais_id,
       c.country_name AS pais
FROM public.event_current c
JOIN public.event_version v ON v.event_version_id = c.event_version_id
WHERE v.mode = 'live' AND c.load_type = 'live_feed' AND NOT c.is_synthetic;

CREATE OR REPLACE VIEW bi.replay AS
SELECT event_id AS id,
       to_timestamp(event_time / 1000.0) AS fecha_utc,
       to_timestamp(current_updated / 1000.0) AS actualizado_utc,
       replay_at AS reproducido_utc,
       mag AS magnitud,
       depth_km AS profundidad_km,
       longitude AS longitud,
       latitude AS latitud,
       country_id AS pais_id,
       country_name AS pais
FROM public.replay_event_current
WHERE NOT is_synthetic;

COMMENT ON VIEW bi.historico IS 'Catalogo historico M >= 4, 2024 y 2025 completos y 2026 antes del 1 de diciembre UTC; un ID por evento.';
COMMENT ON VIEW bi.live IS 'Version vigente de eventos reales del flujo live; separado del historico y del replay.';
COMMENT ON VIEW bi.replay IS 'Version vigente de eventos reales reproducidos; no es el flujo live.';

REVOKE ALL ON SCHEMA bi FROM PUBLIC;
GRANT USAGE ON SCHEMA bi TO observatorio_reader;
GRANT SELECT ON bi.historico, bi.live, bi.replay TO observatorio_reader;
