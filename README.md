<img src="docs/images/nilefin.svg" width="64" alt="NileFinReports">

# NileFinReports

Organize standalone and consolidated statements, trace financial figures to
source pages and build a reviewable dataset for accounting research. The
Egyptian catalog works with your own PDFs. A separate public SEC sample
lets you explore the software before adding private documents.

[Quick start](#quick-start-no-private-data-required) · [Arabic guide](README_AR.md) · [Documentation website](https://hassanaly1297-afk.github.io/NileFinReports/) · [Benchmark](docs/BENCHMARK.md) · [Releases](https://github.com/hassanaly1297-afk/NileFinReports/releases)

**2.0.0rc18 · Public Research Preview (release candidate)**

This is not a Stable or production-certified release. RC18 includes Pillow-free
PDF/OCR processing, layout-aware candidate extraction, expanded bilingual
workflow, reviewed financial models, batch Excel round-trip and verified
workspace backups. In the preceding RC17 development pilot, 18 selected
financial values matched across three real reports. This was not a held-out
accuracy benchmark; earlier pilots included abstentions and errors. Always
verify extracted values against the original statements. See
[RC18 scope and limitations](docs/RC18_PUBLIC_PREVIEW.md) and
[roadmap to Stable](ROADMAP_TO_STABLE.md).

**RC16 archived release:** [Zenodo DOI 10.5281/zenodo.25457650](https://doi.org/10.5281/zenodo.25457650). [All versions (concept DOI)](https://doi.org/10.5281/zenodo.25454173); [RC15 archive](https://doi.org/10.5281/zenodo.25454174). Cite the software and original financial data sources separately.

## Researcher workflow

Open the Windows launcher, choose a report directory, and open the catalog.
Indexing creates fingerprints only; it is not financial extraction. Add any
missing issuer in the registry. From a local report, open **Review & extract**,
confirm the report identity, explicitly choose the extraction mode, examine
candidate rows and transcribe values with a page, reviewer, currency and unit.
Only the saved reviewer attestations enter the research panel. Download the
reviewed panel/evidence workbook and use the separate Excel batch-ratio
template for manually prepared data. Company/year discovery supports registry sources, SEC with a fair-access contact, and an optional authorized Brave key. Links are candidates only; confirm public access, identity and the original PDF before approval.

[Workflow guide and limitations](docs/WORKFLOW_RC16.md) · [الدليل العربي](README_AR.md)

## What works

- SQLite report registry, source-link discovery, candidate/review/exclusion tracking, backups and coverage exports.
- Separate global fact store with exact decimal values, issuer IDs, currency, reporting periods, filing dates, source URL and evidence locator. SEC JSON, selected SEC bulk formats, canonical CSV/gzip and a conservative XBRL/iXBRL subset.
- Read-only global browser view in English/Arabic, temporal filters, source links and filtered CSV/JSON export (up to 500 displayed rows). Local registry management through a loopback-only dashboard.
- Financial ratios, DCF, WACC, FCFF/FCFE, Piotroski, Altman, Modified Jones and earnings persistence; input and model applicability restrictions are documented.
- Native PDF and OCR candidate extraction, including a restricted Linux worker, and local text/fact retrieval with provenance. Reviewer-selected Arabic-Indic integer cells using an independent font-template classifier and Tesseract comparison, [documented here](docs/CELL_OCR.md). Optional OpenAI/Ollama candidate triage; not a complete generative RAG system.

## Quick start (no private data required)

Requires Python 3.11+ and a writable workspace directory. The standard-library core has no runtime dependencies. For a clean installation, extract the repository, open a terminal in it, then:

```sh
python -m venv .venv
# Activate: Windows PowerShell: .venv\Scripts\Activate.ps1
# Linux/macOS: source .venv/bin/activate
python -m pip install .
nilefin --version
nilefin workspace my-demo --demo
```

Open **http://127.0.0.1:8765** in your browser; Ctrl+C stops the local service. The demo includes a synthetic registry and 176 public SEC numeric records across four issuers. `--demo` requires a fresh workspace; restart with `nilefin workspace my-demo` (without `--demo`). To start an empty personal workspace instead, use `nilefin workspace my-research`. No historic SEC ZIPs, private data or API credentials are required. The workspace contains separate `reports.sqlite`, `global.sqlite` and `cell-reviews.sqlite` files. Keep them separate. Use `--init-only` to create databases without serving, and `--port 8766` if the default port is occupied.

Optional DuckDB/Parquet verified snapshots: see [analytics](docs/ANALYTICS.md). Python 3.11+ is required. OCR uses PDFium-rendered pixel buffers and bounded NumPy transforms; all declared installation extras are Pillow-free.

For an offline core installation use a separately delivered Wheel: `python -m pip install --no-index --no-deps nilefinreports-2.0.0rc18-py3-none-any.whl`. Windows: `INSTALL_WINDOWS.bat`, then `RUN_WINDOWS.bat` (optional workspace argument; opens a graphical launcher). Linux: `sh INSTALL_LINUX.sh`, then `sh RUN_LINUX.sh`. These wrappers use a user-data workspace by default. Use only package assets explicitly listed and tested in the matching Release; native executable redistribution requires a separate security gate. The historical `START_WINDOWS.bat` and `start.sh` launch the private dataset edition when present; they are not required for a new installation.

```sh
nilefin --db my-research/global.sqlite global-import my-facts.csv --format csv
nilefin --db my-research/global.sqlite global-summary
nilefin --db my-research/global.sqlite global-export my-export.csv
nilefin copy-db my-research/global.sqlite global-backup.sqlite --kind global
nilefin copy-db global-backup.sqlite restored-global.sqlite --kind global
```

The import format is the exact column schema in `examples/global_seed_dated.csv`. For reviewed literal Excel data, install `python -m pip install '.[research]'` and use `global-import input.xlsx --format xlsx --trusted-document`. XLSX requires one worksheet, canonical headers, no formulas/macros/external workbooks, and at most 100,000 rows. Keep financial values as text for exact decimal precision; Excel numeric cells may already have lost precision. This is not a general financial-statement spreadsheet mapper or a sandbox. Backup/restore always requires a new destination. Do not overwrite live files; stop the dashboard before switching workspaces.

Optional capabilities (not part of the dependency-free core): install `pip install '.[research,pdf,ocr,structured,econometrics]'`; OCR also needs compatible Tesseract language models. Restricted processing of untrusted PDFs requires the supported Linux isolation worker; elsewhere it fails closed. OCR and live AI are experimental, off by default, and do not approve data automatically. The trusted-document flag is not an isolation mechanism. [Usage](docs/USAGE.md) · [Arabic](README_AR.md) · [Security](SECURITY.md) · [Authentication and credentials](docs/AUTHENTICATION.md).

## Develop and contribute

```sh
python -m pip install -e '.[dev]'
python -m pytest -q
```

See [developer guide](docs/DEVELOPERS.md), [Arabic guide](docs/AR.md), [contribution guide](CONTRIBUTING.md), [roadmap](ROADMAP.md), and [release instructions](docs/PUBLISH.md). See [the CI runs](https://github.com/hassanaly1297-afk/NileFinReports/actions) for the current branch and [verification](docs/VERIFICATION.md) for version-specific results.

## Known limits

The 1,000-company real-data target, representative 99% OCR accuracy, full taxonomy and iXBRL validation, PostgreSQL and full alternative database backend parity (DuckDB/Parquet read-only export is implemented), live generative AI, independent security audit, native Windows installer and full end-to-end verification on each operating system remain incomplete. Candidate data and derived totals require review. This software is not an accounting audit, investment recommendation or substitute for original filings.

## License

MIT for original code; data, dependencies, OCR models and third-party assets retain their own terms. See [third-party notices](THIRD_PARTY_NOTICES.md). Report suspected vulnerabilities privately, without attaching confidential documents.

## Acceptance and data quality

`nilefin --db global.sqlite global-quality --start 2021 --end 2025` reports coverage of six annual core facts for each issuer. Add `--as-of YYYY-MM-DD` to exclude later filings. A complete year requires sourced consolidated facts in the same currency and fiscal end, annual flow periods, no conflicting values, and an exact balance-sheet equation. Coverage is not authenticity verification or confirmation of all statement lines.

For the GitHub runnable gate, first install dev dependencies. From an extracted **release ZIP** (not a changed checkout), run `python tools/release_gate.py . --output ../acceptance-evidence` with the dev dependencies installed. It verifies the manifest, required documentation, version, selected privacy checks, regression suite and real sample import/export/reimport. Use `--private` for the complete research bundle. `--stable` returns nonzero because external acceptance has not been established. This is the regression/integrity component of the local runnable gate. Run `python tools/installed_smoke.py /path/to/built.whl --output ../installed-evidence` for a separate clean installation and live HTTP workflow. Both must pass; neither constitutes an independent audit. See [verification](docs/VERIFICATION.md).

## Release evidence

See [local verification](docs/VERIFICATION.md), [threat model](docs/THREAT_MODEL.md) and [acceptance matrix](docs/ACCEPTANCE_MATRIX.md). Real-scanned-document pilot results do not meet the 99% OCR target; do not rely on OCR candidates without checking the source.

## Human review and resumable bulk imports

See [review workflow](docs/HUMAN_REVIEW.md) for bounded source previews and explicit decisions. `nilefin --db global.sqlite global-sec-resume companyfacts.zip --max-companies 100` imports selected annual core candidates and checkpoints each issuer. It does not certify company coverage. Run the same command to continue. [External completion](docs/EXTERNAL_COMPLETION.md) describes the user-run launcher.

## Egyptian report catalog and research panel (RC9)

The public repository contains synthetic fixtures and the previously retained small public-source sample, not the private Egyptian corpus. The separate private edition preserves the original research databases and adds a reconciled case snapshot (850 target slots; not verified coverage) and PDF fingerprints. Extract your own PDF archives into a folder you authorize; no original file is modified.

```powershell
nilefin --db data/EGX100_RESEARCH.sqlite scan-folder "D:\FinancialReports"
nilefin --db data/EGX100_RESEARCH.sqlite dashboard --port 8765 --local-root "D:\FinancialReports"
nilefin research-panel reviewed-packets.json panel.xlsx --format xlsx
```

Open http://127.0.0.1:8765/catalog?lang=en. Search by ticker/name, year and statement type; select a local PDF or source link and export filtered registers. A filename, hash match or OCR candidate is **not** an authenticity decision. Work with a private database copy. No cloud transfer; default scan checks file headers and content hashes without parsing; restricted Linux OCR remains optional. See [research workflow](docs/RESEARCH_CATALOG.md) for schemas and limits.

Trusted OCR reports actual OS resource-limit support; macOS may report unavailable caps and Windows has no POSIX resource limits. Do not process untrusted PDFs with this mode. The restricted Linux workflow remains separate.

## RC17 workspace candidate

The launcher opens the local workspace home for PDF import, folder indexing, report review, online source intake and Excel batch analysis. See [scope and upgrade notes](docs/RC17_ACCEPTANCE.md). RC17 is not yet a Stable release.
