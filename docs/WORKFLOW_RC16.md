# Report-to-panel workflow / مسار التقرير إلى قاعدة بحثية

RC16 is a research preview, not a stable product. The public source includes
no private Egyptian reports. The RC16 source distribution is archived at [DOI 10.5281/zenodo.25457650](https://doi.org/10.5281/zenodo.25457650); the original RC15 archive remains separately citable. Read the [security policy](https://github.com/hassanaly1297-afk/NileFinReports/blob/main/SECURITY.md)
and [benchmark](BENCHMARK.md) before relying on extracted values.

## Start, stop and recover

Windows source: extract the release; install Python 3.11+ from its official
site and run INSTALL_WINDOWS.bat once, then RUN_WINDOWS.bat. It starts a Tk
launcher using pythonw. Choose a particular folder (not the whole disk), and
select Open. The launcher holds the workspace lock, binds loopback, uses an
available port if 8765 is occupied, and opens the correct browser URL. Keep
the launcher open. Stop waits for active HTTP requests; Exit stops and closes
it. Open again to reuse the databases and folder selection. CLI alternative:

```sh
python -m pip install ".[research,pdf,ocr]"
nilefin workspace my-research --local-root /path/to/selected/reports
```

This is not a signed Setup.exe; dependencies and Tesseract are external.
The portable Windows CI build is a candidate. It cannot be called an
independently validated installer. Use the packaged RUN_PORTABLE.vbs only
from the verified complete portable folder. OCR diagnostics lists detected
languages; install eng, ara and fas from a trusted distribution. Detection
checks common Windows Tesseract paths, but installation is not automated.

## Index, extract, review, export

1. Add the real company (ticker and Arabic/English names) in Registry.
2. In Report catalog, scan the selected folder. File fingerprints and paths
   are not financial values or authenticated cases. Existing matching hashes
   are reused and originals are unchanged. A file changed since scanning is
   rejected on opening or review.
3. Open **Review & extract**. The preview link opens the registered PDF
   in a new browser tab; the download link is a separate attachment. The
   browser's PDF viewer may download when its own settings disable viewing.
4. Confirm the issuer, fiscal year, annual/quarterly frequency and scope
   against the title and auditor's report. Record reviewer and evidence note.
5. Extract candidates from up to 20 first pages / 25 MB, using the trusted
   PDF text or hybrid OCR mode only for trusted files. Restricted mode
   requires Linux seccomp and never silently falls back. Candidate tokens,
   page and extracted row text are displayed; the user must determine the
   correct column, note references, signs, period and unit.
6. For an annual reviewed identity, expand a financial field and transcribe
   the verified decimal with currency, scaling unit, page, reviewer and note.
   No value is auto-approved. A stale edit is rejected; history is retained.
   A conflict of units/currency stops calculation. Do not transcribe a
   comparative column as the current-year value. Prior-period assets/equity
   must be from comparable period and scope. This remains manual attestation,
   not proof of audit or authenticity.
7. Open Research panel. Excel combines comparable annual rows and source
   evidence, and CSV retains evidence by value. Multiple approved reports for
   the same issuer/year/scope fail the panel gate until reconciled. Do not
   treat missing values as zero. Ratios use only supplied values.

## Batch ratios

Use the Batch ratios page to download the workbook template. Enter one row
per issuer, fiscal year and statement scope, with ISO currency (e.g. EGP),
unit, source note and reviewed decimal values. Leave unknown fields blank.
Copy complete rows including headers and paste into the form; submit once.
The current web form has a 64 KB limit; larger datasets should use the
following CLI (maximum 10,000 rows, trusted local Excel only):

```sh
nilefin batch-ratios reviewed.xlsx results.xlsx --trusted-document
nilefin batch-ratios reviewed.csv results.csv
```

Output workbook preserves exact decimals as text, includes source notes,
and avoids executing spreadsheet formulas. The analysis does not establish
whether inputs are audited or compare currency-converted performance.
Percentages in the browser use two decimal places; the exported rate is the
decimal ratio. Blank ratio means absent inputs or a zero denominator.
The prior global-fact XLSX import remains a separate canonical schema.

## Online discovery

Use Online sources with a specific public disclosure/investor-relations page.
The program contacts it only with explicit consent and existing public
network/robots restrictions. Results are suggested links, not verified
filings; a direct PDF is not proof of issuer or period. It does not run a
universal search-engine crawl or bypass paywalls and does not automatically
download files.

## ملخص عربي

اختر مجلد التقارير ثم اضغط تشغيل. أضف الشركات إلى السجل عند الحاجة. افحص
الملفات ثم افتح مراجعة واستخراج. تحقق من هوية التقرير ومن الأعمدة والسنوات
والوحدات ثم أدخل الأرقام الصحيحة يدوياً مع دليل ورقم الصفحة. لا يعتمد
البرنامج مرشحات OCR تلقائياً. تعرض اللوحة البحثية النسب من القيم التي
راجعتها وتصدر البيانات مع الأدلة. استخدم قالب النسب الجماعية للبيانات
المعدة يدوياً من عدة شركات وسنوات. أوقف الخادم من النافذة ثم أعد فتحه
لاستعادة البيانات. لا ترسل ملفات البحث الخاصة إلى GitHub أو Zenodo.

## Outstanding validation

Independent Windows desktop/installer acceptance with a real user, automatic
installation and legal packaging of OCR language models, reliable numeric
OCR across representative Egyptian bilingual and scanned statements,
full drag-and-drop uploads, background resumable extraction and a complete
accounting interpretation model are outstanding. RC16 does not claim these
capabilities merely because its synthetic report-to-panel regression passes.
