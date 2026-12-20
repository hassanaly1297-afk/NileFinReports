# Acceptance matrix (local and external evidence are separate)

| Requirement | Code / method | Evidence / status |
|---|---|---|
| Source package integrity and privacy boundary | tools/release_gate.py | Fresh evidence directory, manifest before and after execution, source/evidence digests, optional externally supplied expected manifest hash; limited pattern and file-type checks only |
| Financial fact input validation | globaldb.validate/ingest; tests/test_final_gate.py | tested, including atomic rejection of malformed types |
| Annual completeness and no future filings | quality.annual_coverage | tested on four issuers plus conflicting/currency/period cases; no independent verification |
| Sample import/export/reimport | release_gate.py | executed on a fresh temporary SQLite database |
| Linux regression | pytest; tests/ | 438 local tests passed; Ubuntu, Windows and macOS matrix passed for v2.0.0rc13 |
| Million-value synthetic benchmark | tools/benchmark_checkpoint.py | fresh one-million-record completed import, final validation rerun after timeout; no repeated-run median |
| Restricted PDF worker | secure_pdf.py | regression, historical synthetic fixtures, and three-page real-scan pilot (6/16 numeric slots); target not met |
| Real 1,000 companies | SEC / snapshot connectors | blocked by inaccessible archives; 4 complete annual six-field issuers only |
| Reviewer-guided numeric cells | digits.py / cell_pdf.py | Linux sandbox tested; 10/10 on reused development cells, 3/10 on two separate pages, seven abstentions; no automatic approval |
| 99% representative OCR | external reference corpus + alternative engine | Previous automatic pilot 6/16; guided holdout 3/10 is a distinct protocol. 99% not established |
| Full XBRL/iXBRL taxonomy | xbrl.py / inline.py | subset only |
| Live AI / generative RAG | ai.py / local_ai.py / docsearch.py | offline retrieval and mock tests only; live inference not established |
| PostgreSQL, DuckDB, Parquet | external dependencies | not established |
| Windows EXE/installer, macOS, Docker | supplied build/CI files | macOS/Windows Python CI and Linux Docker smoke passed; native EXE/installer not verified |
| External CVE/security scanners and independent audit | security workflow | RC13 runtime/scanner CI and CodeQL completed; no independent auditor |
| Publication | docs/PUBLISH.md | GitHub v2.0.0rc13 public prerelease with wheel and sdist; PyPI and Zenodo not published |

| Human review ledger | reviewdb.py, cell_pdf.py, dashboard.py | Restricted worker previews; local HTTP acceptance/rejection, stale revision rejection and export; human attestations only |
| SEC resumable import | resume.py | Fixture archive: per-issuer checkpoint, resume, bad later member, idempotence. No full official archive downloaded |
| Descriptive financial quality | snapshot.py | Reject inconsistent accounting equation and annual flow starts; no PIT use |
| External completion launcher | tools/external_completion.py | Diagnostics and local commands exercised; internet/build actions require external environment |

The `--stable` gate fails closed until the outstanding criteria are supported by independently reviewed evidence. Do not interpret local acceptance as Stable approval.

See [threat model](THREAT_MODEL.md) and [verification](VERIFICATION.md). An external manifest digest is an integrity check only, not publisher authentication.

| Recovery: global database separation | globaldb.database | rejects a registry/review store before creating global tables; tests/test_recovery.py |
| Recovery: review conflicts | reviewdb.approved | multiple current attestations quarantined until explicit review reconciliation; tests/test_recovery.py |
| Recovery: English alternative | cell_pdf.english_cell | separately labelled, strict signed decimal grammar, real guided-cell pilot only; 99% not established |
| Recovery: source-bound external import | tools/external_completion.py | isolated interpreter resolves selected source even with conflicting PYTHONPATH; tests/test_recovery.py |
