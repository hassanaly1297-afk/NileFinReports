"""Optional read-only analytical snapshots of the authoritative SQLite fact store.

No numeric coercion, external extensions, data approval, or modification of the
original store. DuckDB and Parquet copies are intentionally not write backends.
"""
from contextlib import closing
from pathlib import Path
import hashlib
import json
import shutil
import sqlite3
import tempfile
from . import globaldb

COLUMNS = ('id', *globaldb.FIELDS, 'acquired_at')
QUERY = """SELECT f.id,e.entity_id,e.name,e.country,e.market,e.ticker,
f.taxonomy,f.concept,f.unit,f.start,f.end,f.filed,f.form,f.scope,f.accession,
f.value,f.source,f.locator,f.status,f.acquired_at
FROM global_facts f JOIN global_entities e USING(entity_id) ORDER BY f.id"""


def _digest(cursor):
    digest = hashlib.sha256()
    count = 0
    while rows := cursor.fetchmany(2048):
        for row in rows:
            digest.update(json.dumps(list(row), ensure_ascii=False,
                                     separators=(',', ':')).encode('utf-8') + b'\n')
            count += 1
    return count, digest.hexdigest()


def snapshot(source, destination, kind):
    """Export an immutable, verified snapshot; destination must not exist."""
    if kind not in ('duckdb', 'parquet'):
        raise ValueError('Expected duckdb or parquet format')
    source, destination = Path(source), Path(destination)
    if not source.is_file() or source.is_symlink():
        raise ValueError('Expected an existing regular SQLite database')
    if destination.exists() or destination.is_symlink():
        raise FileExistsError('Destination exists; select a new file')
    if not destination.parent.is_dir():
        raise ValueError('Destination parent must exist')
    try:
        import duckdb
    except ImportError as exc:
        raise ValueError('Install nilefinreports[analytics]') from exc
    # The transaction gives the digest and copy the same consistent source view.
    with closing(sqlite3.connect(source.resolve().as_uri()+'?mode=ro', uri=True)) as src:
        src.execute('PRAGMA trusted_schema=OFF')
        src.execute('BEGIN')
        names = {row[0] for row in src.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {'global_entities', 'global_facts'} <= names or names & {'reports','review_cells'}:
            raise ValueError('Expected a global fact store')
        if src.execute('PRAGMA integrity_check').fetchone() != ('ok',) or src.execute('PRAGMA foreign_key_check').fetchone():
            raise ValueError('Source SQLite integrity or foreign key check failed')
        with tempfile.TemporaryDirectory(prefix='.nilefin-analytics-', dir=destination.parent) as temp:
            temp = Path(temp)
            target = temp / ('facts.duckdb' if kind == 'duckdb' else 'facts.parquet')
            db = target if kind == 'duckdb' else temp / 'working.duckdb'
            with closing(duckdb.connect(str(db), config={'autoload_known_extensions': 'false',
                                                        'autoinstall_known_extensions': 'false'})) as dst:
                # Identifiers are constants, not caller input.
                schema = ','.join('"'+col+'" VARCHAR NOT NULL' for col in COLUMNS)
                dst.execute('CREATE TABLE facts (' + schema + ', PRIMARY KEY(id))')
                insert = 'INSERT INTO facts VALUES (' + ','.join('?' for _ in COLUMNS) + ')'  # nosec B608 - constant field count, bound values
                cursor = src.execute(QUERY)
                while rows := cursor.fetchmany(2048):
                    dst.executemany(insert, rows)
                expected = _digest(src.execute(QUERY))
                if kind == 'parquet':
                    dst.execute('COPY (SELECT * FROM facts ORDER BY id) TO ? (FORMAT PARQUET)', [str(target)])
                    actual = _digest(dst.execute('SELECT * FROM read_parquet(?) ORDER BY id', [str(target)]))
                else:
                    actual = _digest(dst.execute('SELECT * FROM facts ORDER BY id'))
                if expected != actual:
                    raise ValueError('Analytical snapshot verification failed')
            if kind == 'duckdb':
                with closing(duckdb.connect(str(target), read_only=True)) as reopened:
                    if _digest(reopened.execute('SELECT * FROM facts ORDER BY id')) != expected:
                        raise ValueError('Reopened DuckDB verification failed')
            # Exclusive creation: never overwrite a destination, including a racing writer.
            with destination.open('xb') as out:
                try:
                    with target.open('rb') as stream:
                        shutil.copyfileobj(stream, out)
                except BaseException:
                    out.close()
                    destination.unlink(missing_ok=True)
                    raise
    return {'format': kind, 'rows': expected[0], 'canonical_sha256': expected[1],
            'destination': str(destination.resolve()), 'status': 'snapshot_only'}
