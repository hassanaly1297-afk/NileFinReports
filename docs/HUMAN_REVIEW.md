# Financial cell review / مراجعة الخلايا المالية

Linux restricted worker, `.[cell-ocr]`, Arabic fonts and Tesseract ara/fas required. Never bypass sandbox for unknown PDFs. Review a local PDF in your normal trusted document viewer, prepare the region JSON described in [CELL_OCR](CELL_OCR.md), and supply its known source URL. The source URL is metadata only; no network fetch. Set the shell variable `FILING_URL` to the direct URL of the actual source filing before running this example:

```sh
nilefin --db cell-reviews.sqlite cell-review-intake report.pdf regions.json --ticker ABC --kind consolidated --currency EGP --unit thousands --source "$FILING_URL"
nilefin --db registry.sqlite dashboard --review-db cell-reviews.sqlite
```

Navigate to http://127.0.0.1:8765/cells?lang=ar . Use the page and cell raster previews, check the original PDF and unit/period/field, type the signed decimal value (no grouping separator), provide reviewer name and evidence note, explicitly confirm and accept or reject. The last decision controls export; history remains. A stale form is rejected. `cell-review-export reviewed.json` exports only latest accepted decisions. Use a separate review SQLite file; it contains sensitive raster previews and must remain private. This is manual attestation, not independent verification, and no automatic posting into global facts or PIT data. The UI shows first 100 cells; CLI lists up to 1000. Coordinates are reviewer-selected; current OCR still fails hard scans. The thumbnail does not replace checking the original. No cryptographic authentication of reviewer identity.

بالعربية: حدد الخلية في ملف regions.json بعد مراجعة التقرير الأصلي، وشغّل أمر الاستيراد أعلاه ثم افتح الواجهة. لا تعتمد الاقتراح تلقائيًا، واكتب القيمة التي قرأتها بنفسك حتى لو كانت سالبة أو عشرية، وأكد البند والسنة والعملة والوحدة. كل قرار محفوظ، والبيانات المقبولة لا تدخل تلقائيًا في الاختبارات التاريخية.

When several cells have latest accepted attestations for the same ticker, scope, year and field, all of those cells are withheld from `figures`. Inspect `conflicts` and `withheld_count`; reconcile by checking original filings, then append explicit decisions to reject superseded/duplicate attestations. The history is preserved. English OCR is a separately labelled candidate, never a selected truth. Older review records remain readable.
