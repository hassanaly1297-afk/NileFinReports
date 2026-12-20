# Reviewer-guided Arabic-Indic integer cells

This optional Linux-only workflow addresses Arabic numeric recognition separately from accounting-row recognition. It is **not** automatic table segmentation, period detection, signed/decimal recognition, or an approval mechanism. The original `secure-pdf` remains available for automatic page candidates. Use it and the original statement to locate cells; select only one unsigned integer cell at a time. No accounting values from the reference documents were used to create the glyph templates.

## Install and use

Install the optional `cell-ocr` extra (`python -m pip install '.[cell-ocr]'`), native `libseccomp`, `libtesseract`, Arabic and Persian language data, and local Arabic fonts (e.g. `fonts-noto-core` on Debian/Ubuntu). The program generates digit templates from local installed fonts and does not redistribute fonts. On an unsupported OS or when the sandbox or dependencies are absent it fails rather than using an unconfined PDF parser.

Create a UTF-8 JSON array with one entry per manually selected cell. Coordinates are **fractions of the displayed page** (top-left origin, left/top/right/bottom), independent of page dimensions. Example only, not coordinates of an actual financial report:

```json
[{"page":5,"field":"assets","period":"2025","bbox":[0.30,0.40,0.46,0.42]}]
```

Use a clean crop around the entire number, excluding adjoining cells, column labels, notes and horizontal rules. Page is one-based. Field must be a supported accounting label (`assets`, `liabilities`, `equity`, etc.). The year and mapping are provided by the reviewer, not inferred. Do not enter signed numbers, decimal amounts, punctuation or Western digits into this specialized mode. The old OCR or manual transcription remains necessary for those cases. Up to 40 cells per call, 500-page index bound, 25 MB source PDF, 16M pixels/page and resource/time limits apply.

```sh
nilefin secure-cells report.pdf regions.json --dpi 180 --output cells.json
```

The JSON includes document SHA-256, page, supplied period/field, normalized and pixel bounding boxes, glyph candidate, per-digit distance and margin, alternative Tesseract candidate (strict single unsigned token, preserving grouping separators), agreement and abstention reason. The Arabic/Persian OCR pass keeps punctuation and letters; ambiguous words or conflicting crop readings are withheld. The separate English candidate can retain a signed or decimal token for review. A raw-line pass also supplies `tesseract_grouped_candidate` when a single token has at least two explicit valid thousands separators. This is independent candidate evidence and may still be wrong. All outputs have `status=candidate` and `review_required=true`; even agreement does not establish a correct financial value. Distances/margins are heuristic, not calibrated probabilities. Validate full number, sign, column, period, currency, unit and source against the original, then use the existing reviewed-figures workflow. No OCR output is automatically ingested into SQLite.

## Observed performance and limits

Ten development cells from two previously used consolidated statements yielded ten matching candidates. Two additional reports not used in model construction yielded three exact candidates and seven abstentions among ten manually selected cells. These small, reviewer-guided samples do not establish representative accuracy or automatic extraction performance. The glyph model remains frozen for those test cases; private references are not shipped in the public source. The separate automatic-page benchmark has its own protocol and remains below target.
