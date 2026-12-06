CREATE TABLE repositories (
    id INTEGER PRIMARY KEY,
    repository_key TEXT NOT NULL UNIQUE CHECK(length(repository_key) BETWEEN 3 AND 161)
) STRICT;

CREATE TABLE snapshots (
    id INTEGER PRIMARY KEY,
    repository_id INTEGER NOT NULL REFERENCES repositories(id),
    commit_oid TEXT NOT NULL CHECK(
        length(commit_oid) IN (40, 64) AND commit_oid NOT GLOB '*[^0-9a-f]*'
    ),
    UNIQUE(repository_id, commit_oid)
) STRICT;

CREATE TABLE version_bindings (
    package TEXT NOT NULL CHECK(length(package) BETWEEN 1 AND 200),
    version_key TEXT NOT NULL CHECK(length(version_key) BETWEEN 1 AND 128),
    version TEXT NOT NULL CHECK(length(version) BETWEEN 1 AND 128),
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id),
    requested_ref TEXT NOT NULL CHECK(length(requested_ref) BETWEEN 1 AND 240),
    source_ref TEXT NOT NULL CHECK(length(source_ref) BETWEEN 1 AND 255),
    provenance TEXT NOT NULL CHECK(provenance = 'local_git_assertion'),
    PRIMARY KEY(package, version_key)
) STRICT;
CREATE INDEX version_bindings_by_snapshot ON version_bindings(snapshot_id);

CREATE TABLE source_files (
    id INTEGER PRIMARY KEY,
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id),
    path TEXT NOT NULL CHECK(length(path) BETWEEN 1 AND 1024),
    blob_oid TEXT NOT NULL CHECK(
        length(blob_oid) IN (40, 64) AND blob_oid NOT GLOB '*[^0-9a-f]*'
    ),
    sha256 TEXT NOT NULL CHECK(length(sha256) = 64 AND sha256 NOT GLOB '*[^0-9a-f]*'),
    original BLOB NOT NULL CHECK(length(original) <= 524288),
    UNIQUE(snapshot_id, path),
    UNIQUE(snapshot_id, id)
) STRICT;

CREATE TABLE headings (
    id INTEGER PRIMARY KEY,
    file_id INTEGER NOT NULL REFERENCES source_files(id),
    parent_id INTEGER,
    level INTEGER NOT NULL CHECK(level BETWEEN 1 AND 6),
    title TEXT NOT NULL,
    line INTEGER NOT NULL CHECK(line >= 1),
    CHECK(parent_id IS NULL OR parent_id < id),
    UNIQUE(file_id, line),
    UNIQUE(file_id, id),
    FOREIGN KEY(file_id, parent_id) REFERENCES headings(file_id, id)
) STRICT;

CREATE TABLE chunks (
    sha256 TEXT PRIMARY KEY CHECK(length(sha256) = 64 AND sha256 NOT GLOB '*[^0-9a-f]*'),
    original BLOB NOT NULL CHECK(length(original) BETWEEN 1 AND 65536)
) STRICT;

CREATE TABLE occurrences (
    id INTEGER PRIMARY KEY,
    snapshot_id INTEGER NOT NULL,
    file_id INTEGER NOT NULL,
    chunk_sha256 TEXT NOT NULL REFERENCES chunks(sha256),
    heading_id INTEGER,
    start_byte INTEGER NOT NULL CHECK(start_byte >= 0),
    end_byte INTEGER NOT NULL CHECK(end_byte > start_byte),
    start_line INTEGER NOT NULL CHECK(start_line >= 1),
    end_line INTEGER NOT NULL CHECK(end_line >= start_line),
    text TEXT NOT NULL,
    heading_text TEXT NOT NULL,
    UNIQUE(file_id, start_byte),
    FOREIGN KEY(snapshot_id, file_id) REFERENCES source_files(snapshot_id, id),
    FOREIGN KEY(file_id, heading_id) REFERENCES headings(file_id, id)
) STRICT;
CREATE INDEX occurrences_by_snapshot_chunk ON occurrences(snapshot_id, chunk_sha256);
CREATE INDEX occurrences_by_chunk ON occurrences(chunk_sha256);

CREATE VIRTUAL TABLE occurrence_fts USING fts5(text, heading_text, snapshot_id UNINDEXED);

CREATE TABLE representations (
    id INTEGER PRIMARY KEY CHECK(id > 0),
    fingerprint TEXT NOT NULL UNIQUE CHECK(
        length(fingerprint) = 64 AND fingerprint NOT GLOB '*[^0-9a-f]*'
    ),
    descriptor TEXT NOT NULL CHECK(length(descriptor) BETWEEN 1 AND 8192),
    kind TEXT NOT NULL CHECK(kind IN ('model', 'synthetic')),
    dimensions INTEGER NOT NULL CHECK(dimensions BETWEEN 1 AND 4096),
    dtype TEXT NOT NULL CHECK(dtype = 'float32'),
    metric TEXT NOT NULL CHECK(metric IN ('l2', 'cosine'))
) STRICT;

CREATE TABLE embeddings (
    representation_id INTEGER NOT NULL REFERENCES representations(id),
    chunk_sha256 TEXT NOT NULL REFERENCES chunks(sha256),
    vector BLOB NOT NULL CHECK(length(vector) BETWEEN 4 AND 16384 AND length(vector) % 4 = 0),
    PRIMARY KEY(representation_id, chunk_sha256)
) STRICT;

-- Each entry is the rowid mapping for its generated vec0 table. Occurrences join
-- on (snapshot_id, chunk_sha256), which can have multiple paths and headings.
CREATE TABLE vector_entries (
    id INTEGER PRIMARY KEY CHECK(id > 0),
    representation_id INTEGER NOT NULL,
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id),
    chunk_sha256 TEXT NOT NULL,
    UNIQUE(representation_id, snapshot_id, chunk_sha256),
    FOREIGN KEY(representation_id, chunk_sha256)
        REFERENCES embeddings(representation_id, chunk_sha256)
) STRICT;

CREATE TABLE vector_coverage (
    representation_id INTEGER NOT NULL REFERENCES representations(id),
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id),
    PRIMARY KEY(representation_id, snapshot_id)
) STRICT;
