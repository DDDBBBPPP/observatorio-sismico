-- Additive historical source and country lookup for the Colab rubric.
-- Run only after the archived GeoJSON and database pairs have been reconciled.
CREATE SCHEMA IF NOT EXISTS reference;

CREATE TABLE IF NOT EXISTS reference.country (
    country_id text PRIMARY KEY,
    name text NOT NULL,
    name_es text,
    source_sha256 text NOT NULL CHECK (length(source_sha256) = 64)
);

CREATE TABLE IF NOT EXISTS analytics_history.event_original (
    event_id text NOT NULL,
    updated bigint NOT NULL,
    source_interval_start bigint NOT NULL REFERENCES analytics_history.checkpoint (interval_start),
    original_jsonb jsonb NOT NULL,
    PRIMARY KEY (event_id, updated),
    FOREIGN KEY (event_id, updated)
        REFERENCES analytics_history.event_version (event_id, updated)
);

GRANT USAGE ON SCHEMA reference TO observatorio_reader;
GRANT SELECT ON reference.country, analytics_history.event_original TO observatorio_reader;
