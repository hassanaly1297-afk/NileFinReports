# Release closure register — baseline 01a41ae

Status recorded before remediation. All gates remain mandatory unless specifically optional.

| ID | Priority | Component / defect | Root cause / evidence | Required remediation / test | Initial state |
|---|---|---|---|---|---|
| SEC-01 | P0 | Pillow CVE-2026-137940 | Security run 52191073049; no published patched version in GHSA | Eliminate vulnerable runtime path, verify bundled module absence, retain audit; SEC-PIL | Open |
| SEC-02 | P0 | CodeQL URL substring alert | PR7 thread in test_rc16_workflow.py line 165 | Parse exact HTML href/host; rerun CodeQL | Open |
| SEC-03 | P0 | Network transfer resource limits | Read limit only, no overall body deadline | Bounded streaming, redirect and proxy safeguards; NET-BOUND | Open |
| SEC-04 | P0 | Full dependency/native executable/secret scan | Prior Bandit and pip-audit only | SBOM, package audits, CodeQL, OSV, native scanners, Dependabot review | Open |
| CI-01 | P0 | Cross-platform run failure | Windows 3.13 Tesseract pack HTTP 503, macOS 3.11 cancelled; five jobs passed | Retry bounded downloads; rerun exact matrix | Open |
| DISC-01 | P1 | Real discovery/download | DNS blocked in local environment | Real authorized CI network test, provider lookup, batch filters and download | Open |
| OCR-01 | P1 | Real financial extraction accuracy | Synthetic raster fixtures only | Independent annotated 30-report benchmark | Open |
| OCR-02 | P1 | Long extraction and recovery | 2,000-page/candidate limits; synchronous work; no persistent queue | Durable bounded resumable jobs, failure/restart tests | Open |
| INTAKE-01 | P1 | Large unique corpus | 1,000 duplicated synthetic locations | Distinct files, progress, restart and resource tests | Open |
| LOC-01 | P1 | Arabic/English completeness | Inline bilingual labels | Central catalog, all screens/exports; audited RTL/LTR | Open |
| REVIEW-01 | P1 | Full research case workflow | Candidate vs reviewed enforced; real sample unvalidated | Real identity/value approval, panel and conflict tests | Open |
| FIN-01 | P1 | Financial analytics | Core ratios and previous 850 synthetic rows, advanced models incomplete | Independent missing/negative/zero and comparative tests, broader financial models | Open |
| EXP-01 | P1 | Excel roundtrip | Prior synthetic batch export | Real multi-company workbook, sources, methodology, reimport | Open |
| REC-01 | P1 | Workspace backup and migration | Individual DB copy exists, end-to-end restoration absent | Offline whole-workspace backup and verification; RC16/17 migration tests | Open |
| PKG-01 | P1 | Packaging | Windows nested archive, unsigned; Linux frozen smoke only, macOS package absent | Clean OS executable/installer, architecture tests, direct Release assets | Open |
| UX-01 | P2 | Long operations / button audit | Synchronous extraction, partial localization and navigation | Browser test all actions; preserve current design | Open |
| PUB-01 | P0 | Stable GitHub/Zenodo | Gate not met; PR7 unmerged | Validate exact artifact, merge, tag, releases, DOI, SHA256 | Blocked |
| OPT-01 | P3 | Additional optional integrations | External resources | Evaluate after mandatory gates; not a substitute for core | Open |

Sources: previous FINAL_AUDIT_REPORT and FINAL_ACCEPTANCE_MATRIX; PR7 review threads; issue search (no open issues returned); prior Windows/Linux evidence; full 2026-12-28 user directive. No TODO/FIXME matches in src/tools. This is not evidence of complete code audit.
