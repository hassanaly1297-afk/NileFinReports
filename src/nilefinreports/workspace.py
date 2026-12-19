"""Data-independent, local workspace bootstrap and non-destructive SQLite restore."""
from contextlib import closing
from importlib.resources import files, as_file
from pathlib import Path
import json
import sqlite3
from . import core, globaldb, reviewdb

NAMES = {'registry': 'reports.sqlite', 'global': 'global.sqlite', 'review': 'cell-reviews.sqlite'}
REQUIRED = {'registry': {'companies','reports','exclusions','review_history'},
            'global': {'global_entities','global_facts'},
            'review': {'review_cells','review_events','review_pages'}}


def check_db(path, kind):
    """Check an existing DB without writing or implicitly creating it."""
    if kind not in REQUIRED:
        raise ValueError('Unknown database kind')
    path = Path(path)
    if not path.is_file() or path.is_symlink():
        raise ValueError('Expected an existing regular SQLite database')
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True)) as con:
        con.execute('PRAGMA trusted_schema=OFF')
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not REQUIRED[kind] <= tables or any(tables & s for k,s in REQUIRED.items() if k != kind):
            raise ValueError('Wrong database type; registry, global and review stores must remain separate')
        if con.execute('PRAGMA integrity_check').fetchone()[0] != 'ok' or con.execute('PRAGMA foreign_key_check').fetchone():
            raise ValueError('Database integrity or foreign key check failed')
    return path


def prepare(directory, demo=False):
    """Explicit demo only in a new workspace; never seed existing research data."""
    root = Path(directory).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    paths = {k: root / v for k,v in NAMES.items()}
    if demo and any(p.exists() or p.is_symlink() for p in paths.values()):
        raise ValueError('Demo requires a fresh workspace; restart without --demo')
    for k,p in paths.items():
        if p.exists() or p.is_symlink():
            check_db(p,k)
    # Refuse linked paths that could alias the same SQLite file.
    existing = [p for p in paths.values() if p.exists()]
    if any(a.samefile(b) for i,a in enumerate(existing) for b in existing[i+1:]):
        raise ValueError('Workspace databases must be separate files')
    created = []
    try:
        for k, opener in [('registry',core.database),('global',globaldb.database),('review',reviewdb.database)]:
            p=paths[k]
            if not p.exists():
                with p.open('xb'): pass
                created.append(p)
            with opener(p) as con:
                if demo and k=='registry':
                    for name,kind in [('companies.csv','companies'),('reports.csv','reports')]:
                        with as_file(files('nilefinreports').joinpath('demo',name)) as src:
                            core.import_csv(con,src,kind)
                if demo and k=='global':
                    for name in ('global_seed_dated.csv','rc6_verified_additions.csv','completion_additions.csv'):
                        with as_file(files('nilefinreports').joinpath('demo',name)) as src:
                            globaldb.ingest(con,globaldb.csv_rows(src))
    except BaseException:
        # Roll back only new files created by this invocation; never existing data.
        for p in created:
            p.unlink(missing_ok=True)
        raise
    return {k:str(p) for k,p in paths.items()}


def copy_verified(source,destination,kind):
    """Backup or restore into an unused path, never overwrite live data."""
    src=check_db(source,kind)
    with closing(sqlite3.connect(src.resolve().as_uri()+'?mode=ro',uri=True)) as con:
        con.execute('PRAGMA trusted_schema=OFF')
        core.backup_database(con,destination)
    try:
        check_db(destination,kind)
    except BaseException:
        Path(destination).unlink(missing_ok=True)
        raise
    return {'database_kind':kind,'destination':str(Path(destination).resolve()),'integrity':'ok'}
