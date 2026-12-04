CREATE TABLE IF NOT EXISTS cw_diagnostic (
    id TEXT PRIMARY KEY,
    received INTEGER NOT NULL,
    event TEXT NOT NULL,
    version TEXT NOT NULL,
    build TEXT NOT NULL,
    exception TEXT NOT NULL,
    frames TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS cw_diagnostic_received ON cw_diagnostic(received);
