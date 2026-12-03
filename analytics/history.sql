CREATE SCHEMA IF NOT EXISTS analytics_history;

CREATE TABLE IF NOT EXISTS analytics_history.interval_plan (
    interval_start bigint PRIMARY KEY,
    interval_end bigint NOT NULL CHECK (interval_end > interval_start),
    year integer NOT NULL
);

CREATE TABLE IF NOT EXISTS analytics_history.checkpoint (
    interval_start bigint PRIMARY KEY REFERENCES analytics_history.interval_plan,
    record_count integer NOT NULL CHECK (record_count >= 0),
    source_url text NOT NULL,
    source_format text NOT NULL CHECK (source_format IN ('geojson', 'legacy-2025')),
    source_received_at timestamptz NOT NULL,
    sha256 text NOT NULL CHECK (length(sha256) = 64),
    gzip_sha256 text NOT NULL CHECK (length(gzip_sha256) = 64),
    completed_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS analytics_history.event_version (
    event_id text NOT NULL,
    updated bigint NOT NULL,
    event_time bigint NOT NULL,
    mag double precision NOT NULL CHECK (mag >= 4),
    depth_km double precision,
    longitude double precision NOT NULL CHECK (longitude BETWEEN -180 AND 180),
    latitude double precision NOT NULL CHECK (latitude BETWEEN -90 AND 90),
    country_id text,
    country_name text,
    PRIMARY KEY (event_id, updated)
);

CREATE TABLE IF NOT EXISTS analytics_history.interval_version (
    interval_start bigint REFERENCES analytics_history.checkpoint,
    event_id text NOT NULL,
    updated bigint NOT NULL,
    PRIMARY KEY (interval_start, event_id, updated),
    FOREIGN KEY (event_id, updated) REFERENCES analytics_history.event_version
);

CREATE INDEX IF NOT EXISTS analytics_history_event_time_idx ON analytics_history.event_version (event_time);
CREATE INDEX IF NOT EXISTS analytics_history_version_provenance_idx ON analytics_history.interval_version (event_id, updated);

CREATE OR REPLACE VIEW analytics_history.event_current AS
SELECT DISTINCT ON (event_id) event_id, updated, event_time, mag, depth_km, longitude, latitude, country_id, country_name
FROM analytics_history.event_version
ORDER BY event_id, updated DESC;

CREATE OR REPLACE VIEW analytics_history.coverage AS
SELECT p.year, p.interval_start, p.interval_end, c.record_count, c.source_format,
       c.source_received_at, c.completed_at
FROM analytics_history.interval_plan p
LEFT JOIN analytics_history.checkpoint c USING (interval_start);

GRANT USAGE ON SCHEMA analytics_history TO observatorio_reader;
GRANT SELECT ON analytics_history.event_current, analytics_history.event_version, analytics_history.coverage
TO observatorio_reader;
