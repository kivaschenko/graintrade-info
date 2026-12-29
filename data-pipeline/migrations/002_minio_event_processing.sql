CREATE TABLE IF NOT EXISTS object_processing (
    bucket TEXT NOT NULL,
    object_key TEXT NOT NULL,
    version_id TEXT NOT NULL DEFAULT '',
    etag TEXT NOT NULL,
    dataset TEXT NOT NULL,
    source TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('processing', 'failed', 'completed')),
    attempt_count INTEGER NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
    processing_started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    claim_token UUID UNIQUE,
    silver_path TEXT,
    last_error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (bucket, object_key, version_id, etag)
);

CREATE INDEX IF NOT EXISTS object_processing_status_updated_idx
    ON object_processing (status, updated_at);
