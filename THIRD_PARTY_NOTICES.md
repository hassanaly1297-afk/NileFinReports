# Third-party notices and data boundary

The original NileFinReports code is MIT-licensed. This does not relicense any external report, dataset, model, trademark or dependency.

## Public demonstration facts

`examples/global_seed*.csv`, `examples/rc6_verified_additions.csv` and `examples/completion_additions.csv` contain numerical facts transcribed from public SEC EDGAR filings, with issuer, accession, source URL and locator in each row. Five Amazon liability totals are derived from the four published components; the source locator preserves their derivation. Older seed files overlap; only the three dated/additions files form the 176-record current sample. No original report PDF, company logo or private research report is redistributed in the public package. SEC's [webmaster FAQ](https://www.sec.gov/about/webmaster-frequently-asked-questions) states that public EDGAR filing content is available for access and reuse; see the [dissemination policy](https://www.sec.gov/privacy.htm). No endorsement by SEC or companies is implied. Dates represent the cited filing, not necessarily the first disclosure. Respect source-specific rights and fair-access rules for further acquisition.

`examples/companies.csv`, `reports.csv`, ratio/valuation inputs and `tests/fixtures/` are project-created test material, not actual company reports. The generated scan images are synthetic. No original fonts or model weights are bundled. Historical sample rows have limitations documented by the test suite.

SequelSEC snapshot adapter refers to [SequelSEC datasets](https://zenodo.org/records/22832210) (publisher-declared CC BY 4.0 for derived data). No publisher archive is bundled. Verify checksum, license, source attribution and schema before importing. Original filing dates are unavailable in the described snapshot; descriptive data is separated from dated facts.

## Runtime components

No third-party binaries or Python library code are vendored in the public repository. Optional packages are resolved by pip under their respective licenses; consult their installed distribution metadata and upstream notices. Typical components include pypdf (BSD-3-Clause), pypdfium2 (Apache-2.0/BSD terms and bundled PDFium notices), Pillow (HPND), pdfplumber (MIT), openpyxl (MIT), reportlab (BSD), defusedxml (PSF), lxml (BSD), NumPy (BSD), Tesseract and tessdata (Apache-2.0), and libseccomp (LGPL-2.1). Exact dependency metadata varies by platform/version; the local SBOM is not an exhaustive license or CVE certification. Do not redistribute compiled packages without reviewing bundled notices and licenses. OpenAI and Ollama integrations are optional; no service credentials or model weights included.

## Private data

The user's Egyptian EGX100 research database and source register are retained only in the private full bundle. Do not upload `data/`, old QA files, personal research notes or reports to a public repository without separate authorization and rights verification.

### Optional reviewer-guided cell OCR

Uses NumPy, Pillow, PDFium, Tesseract and local system font glyphs. Font files and language models are **not** redistributed in either package. On Linux the classifier constructs temporary templates from installed Noto Arabic, Amiri, DejaVu or FreeSerif font files. Each font remains subject to its installed license (for example OFL or the applicable FreeFont/DejaVu license); the project does not relicense those components. Consult the OS package copyright files and the corresponding upstream terms before redistributing any font or trained data.

RC8 also provides optional DuckDB analytical export (DuckDB is MIT-licensed).
External OCR models used in local testing were obtained separately from
Tesseract's tessdata_fast project (Apache-2.0); no traineddata is bundled.
No third-party library is relicensed by NileFinReports.
