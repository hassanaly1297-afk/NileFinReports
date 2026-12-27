# RC17 workspace acceptance candidate

This continuation starts from RC16 and the existing Git history. It is not a Stable release.

## New user-facing workflow
- Launcher opens the bilingual workspace home. Existing registry routes remain available.
- Add one or multiple PDF copies (large selections automatically sent one PDF per request, 25 MB per PDF; pause/resume within current browser page) or explicitly authorize a local directory and scan its subdirectories in place. No original is modified. Authorized folders survive restart. Scans are bounded and repeated files are detected by SHA-256.
- Candidate annual slots are shown separately from registered research slots. Parenthesized ticker hints are unverified. A researcher can register a missing company during identity review; both names, period, scope and original-document evidence are required.
- The local collection appears ahead of the historical registry. Preview and download are separate. The existing explicit OCR/transcription/ratio/export workflow remains intact.
- Public disclosure-page link discovery and direct PDF intake use the existing pinned public-IP collector, robots checks, redirect and byte limits. The user must explicitly confirm network access. Imported PDFs remain candidates, not authenticated reports.
- XLSX/CSV upload and batch calculation from the browser: use the template and confirm trusted workbook/reviewed input. Results are downloadable as XLSX/CSV.

## Current boundaries
PDF page rendering is trusted-only unless the existing restricted Linux worker is selected. A PDF header/end marker is an intake check, not malware detection or document authentication. No new automatic OCR approval. Do not interpret index counts or filename hints as verified financial records. The direct network collector cannot access environments that deny direct DNS/public routes; do not disable security checks. Use the public site and manually import a permitted file instead. No company/year search engine, authenticated site connector, download resume, full research project manager, or new advanced valuation modules are claimed here.

## Upgrade
Stop the old launcher and copy the workspace directory as a backup before updating. Use the same workspace directory after installation. New tables are additive (report_intake, report_folders). Imported reports stay in imported-reports next to the registry database. All original local PDF paths remain unchanged. This release candidate needs cross-platform CI and Windows user acceptance before public release.

## Security gate (27 December 2026)
The first RC17 branch security run reported CVE-2026-150312 in pypdf 6.21.4 and CVE-2026-137940 in Pillow 13.0.0. The PDF dependency floor was raised to 7.2 (tested locally with 7.4.2). The Pillow advisory had no fixed version reported; downgrading to 12.3.0 would reintroduce other advisories. The release remains blocked pending a verified fix and clean security workflow. Do not process untrusted files in trusted mode.

## RC17 continuation — 28 December 2026
- Browser directory chooser accepts a selected folder and preserves the relative path as provenance. Nested folders may be excluded; for large directories use in-place indexing (no copying). The browser upload remains bounded to 30 entries and 50 MB total, including non-PDF entries.
- Each file has an independent outcome (imported, already indexed, failed, skipped). Different names for identical bytes retain provenance while reusing an unchanged managed copy. The original files are not moved, renamed or deleted.
- Saved-source search supports company name/ticker, year and scope. These are local registry links, explicitly not live Internet search results. Existing disclosure-page discovery and direct download remain opt-in.
- Linux local test suite: 492 passed, one warning, combined coverage displayed as 84%. Installed-wheel Chromium test: Arabic directory selection, nested path, one authentic PDF, duplicate and malformed entry, preview byte equality and restart passed. The malformed entry was intentionally synthetic.
- Previous RC17 commit's hosted matrix: five jobs passed (three Ubuntu, two Windows), two macOS jobs cancelled. Security runtime audit failed on Pillow CVE-2026-137940; scanner-security passed. No security warning is suppressed and no Stable release is authorized while this advisory remains unresolved.

### RC17 follow-up: large intake, native page ranges and panel filters

- Large selections (>30 files or at least 49 MB) are uploaded sequentially with per-file results, progress, and pause/resume while the browser page stays open. Re-select after a restart; existing copies are detected by SHA-256. A single PDF still has a 25 MB limit. Folder indexing remains a non-copying alternative.
- Native text extraction defaults to the full document (up to 500 pages); select a starting page and optional page count. Candidate page numbers are absolute. Each extraction replaces the candidate snapshot, not reviewed values. OCR starts at page 1 and needs an explicit count (up to 100; restricted Linux up to 20). Full-document OCR, accurate automated cell extraction and real-report validation remain open.
- Reviewed annual panel filters accept comma-separated company tickers, year bounds and scope. Filtered Excel and evidence CSV use the same criteria. Conflicting units and duplicate identities still require reconciliation.
- These are candidate improvements, not a Stable declaration.

### Continued closure work (28 December 2026)
- Native text and trusted hybrid OCR process complete selections automatically in bounded 20-page batches, up to 2,000 pages per selection. Explicit absolute starting page and optional count; Linux restricted worker supports offsets as well (restricted mode requires compatible non-frozen Linux runtime). No successful snapshot is published if a batch fails. Separate extraction reruns replace candidate snapshot, never approved values.
- Review forms offer a plainly labelled unconfirmed draft only when a field has exactly one literal decimal candidate; ambiguous columns remain manual. Reviewer, currency, units and original confirmation remain mandatory. Review history labels and extraction language/scope labels localized.
- Live discovery from up to ten user-supplied public pages returns per-source errors; no search engine API or automated nationwide company search has been certified. Suggested official Juhayna and Telecom Egypt pages were independently located; direct network resolution in the execution environment failed.
- Pillow CVE-2026-137940 still has no patched version listed by GitHub advisory. No audit suppression, no Stable. App does not directly invoke ImageMath, but dependency remains and comprehensive reachability is not proved.
- Synthetic tests are not real financial-report accuracy. Full localization, persistent jobs, candidate accuracy, native install and version-upgrade acceptance remain open.
