# Usage and data provenance

All commands use a local database. `nilefin --help` lists commands; `nilefin COMMAND --help` lists exact arguments. Use distinct registry and global files.

```sh
nilefin --db local.sqlite init
nilefin --db local.sqlite import-companies examples/companies.csv
nilefin --db local.sqlite import-reports examples/reports.csv
nilefin --db local.sqlite coverage --start 2021 --end 2025
nilefin --db local.sqlite backup backup.sqlite
nilefin --db local.sqlite export-coverage coverage.csv --format csv
nilefin ratios examples/ratios.json
nilefin valuation examples/dcf_inputs.json --method dcf
```

The registry examples are synthetic; do not cite them as reports. The global numeric examples described in the README are transcribed/derived public SEC facts. Use the three dated sample files, not the older overlapping historical fixtures. Use `global-export` to export all global rows; the browser CSV export is limited to the same filter and 500 rows as the view. Formula-looking text is escaped for spreadsheet safety; this is not a lossless interchange representation of arbitrary text.

```sh
nilefin --db global.sqlite global-answer AAPL revenue 2025-09-27 --as-of 2026-01-01
nilefin --db global.sqlite global-import CIK0000320193.json --format sec-json --ticker AAPL --country US --market NASDAQ
nilefin --db global.sqlite global-import companyfacts.zip --format sec-bulk
nilefin --db global.sqlite global-snapshot-import us-public-company-fundamentals.csv.gz
```

SEC bulk import is tested with fixtures, not the full original archive; the Company Facts reader permits up to 4 GiB stored, 32 GiB declared expanded data, 50,000 entries and 100 MB per member. It streams JSON per company and does not extract paths. The full actual archive remains untested and may require smaller extracts or review. SEC API fair-access identification is required for live requests. Do not infer original filing dates. The SequelSEC adapter stores a descriptive snapshot separately; it has not been tested on the actual publisher's binary dataset. Do not join it into historical backtests.

Install the optional PDF/OCR dependencies and language models before extraction. `nilefin secure-pdf report.pdf --language eng` requires the restricted Linux worker and fails closed if unavailable. For trusted documents only, `nilefin extract-pdf report.pdf --trusted-document` uses the legacy parser; it is not sandboxed. Never publish unverified extracted candidates as financial facts. To retrieve page evidence, use `global-index-restricted-pdf` and `global-doc-search`. AI triage is optional and not a generative financial assistant. Never include secrets in commands, reports or issue attachments.

### Audit annual data coverage

`nilefin --db global.sqlite global-quality --start 2021 --end 2025 --as-of 2026-12-14` reports company-level completeness and period-level missing/conflicting fields. The fiscal-year label is the year of period end. Unknown filing dates, candidates, quarterly flows, conflicting versions, mixed currencies and inconsistent accounting totals are not automatically counted as complete. This conservative audit does not certify underlying statements.

For manually selected positive Arabic-Indic integer cells, see [CELL_OCR.md](CELL_OCR.md). This is a separate restricted Linux path, not automatic table detection.
