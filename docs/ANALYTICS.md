# Read-only analytical exports

Install Python 3.11+ and `pip install "nilefinreports[analytics]"`.
SQLite is still the authoritative store. Export a fresh verified snapshot:

```sh
nilefin --db global.sqlite global-analytics-export facts.duckdb --format duckdb
nilefin --db global.sqlite global-analytics-export facts.parquet --format parquet
```

Use DuckDB's `facts` table or `read_parquet('facts.parquet')`. Every value,
identifier, date, source, status, locator and acquisition timestamp is stored
as text, preventing binary floating-point loss. Convert to DECIMAL only after
choosing a research-appropriate precision and currency. Export rejects existing
paths and verifies ordered canonical SHA-256 before delivery; it does not
promote evidence, edit SQLite, synchronize databases, add a PostgreSQL backend
or implement distributed writes. Do not publish analyses containing private data.
