-- Persistent simulation jobs are isolated from the core and statistics databases.
CREATE TABLE jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner TEXT NOT NULL,
    status TEXT NOT NULL,
    info TEXT NOT NULL,
    request TEXT NOT NULL,
    snapshot TEXT NOT NULL,
    report TEXT
);
CREATE INDEX jobs_owner_id ON jobs(owner, id);
CREATE INDEX jobs_status_id ON jobs(status, id);
