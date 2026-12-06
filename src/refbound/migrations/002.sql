CREATE TABLE api_snapshots (
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id),
    package TEXT NOT NULL,
    import_package TEXT NOT NULL,
    source_root TEXT NOT NULL,
    mapping_basis TEXT NOT NULL,
    analyzer TEXT NOT NULL CHECK(length(analyzer) = 64),
    issues TEXT NOT NULL CHECK(length(issues) <= 1048576 AND json_valid(issues)),
    files INTEGER NOT NULL CHECK(files BETWEEN 1 AND 2000),
    symbols INTEGER NOT NULL CHECK(symbols BETWEEN 0 AND 20000),
    PRIMARY KEY(snapshot_id, package)
) STRICT;

CREATE TABLE api_files (
    snapshot_id INTEGER NOT NULL,
    package TEXT NOT NULL,
    path TEXT NOT NULL CHECK(length(path) BETWEEN 1 AND 1024),
    blob_oid TEXT NOT NULL CHECK(
        length(blob_oid) IN (40, 64) AND blob_oid NOT GLOB '*[^0-9a-f]*'
    ),
    sha256 TEXT NOT NULL CHECK(length(sha256) = 64 AND sha256 NOT GLOB '*[^0-9a-f]*'),
    original BLOB NOT NULL CHECK(length(original) <= 524288),
    PRIMARY KEY(snapshot_id, package, path),
    FOREIGN KEY(snapshot_id, package) REFERENCES api_snapshots(snapshot_id, package)
) STRICT;

CREATE TABLE api_symbols (
    snapshot_id INTEGER NOT NULL,
    package TEXT NOT NULL,
    name TEXT NOT NULL CHECK(length(name) BETWEEN 1 AND 512),
    shape TEXT NOT NULL CHECK(length(shape) <= 65536 AND json_valid(shape)),
    PRIMARY KEY(snapshot_id, package, name),
    FOREIGN KEY(snapshot_id, package) REFERENCES api_snapshots(snapshot_id, package)
) STRICT;

CREATE TABLE api_locations (
    snapshot_id INTEGER NOT NULL,
    package TEXT NOT NULL,
    name TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('definition', 'signature', 'export', 'deprecation')),
    path TEXT NOT NULL,
    start_byte INTEGER NOT NULL CHECK(start_byte >= 0),
    end_byte INTEGER NOT NULL CHECK(end_byte > start_byte),
    start_line INTEGER NOT NULL CHECK(start_line >= 1),
    end_line INTEGER NOT NULL CHECK(end_line >= start_line),
    PRIMARY KEY(snapshot_id, package, name, role),
    FOREIGN KEY(snapshot_id, package, name) REFERENCES api_symbols(snapshot_id, package, name),
    FOREIGN KEY(snapshot_id, package, path) REFERENCES api_files(snapshot_id, package, path)
) STRICT;
