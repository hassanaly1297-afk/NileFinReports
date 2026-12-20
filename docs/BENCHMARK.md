# Egyptian financial statement pilot

## What the software recovered

Four distinct Arabic Egyptian issuer reports were available for local review.
Three contained consolidated statements and one contained standalone statements.
The first six pages of each document were processed locally on Linux using
the restricted worker, Arabic plus English recognition at 200 dpi. The filing
type was read from the original pages and compared with a text-only suggestion
using a neutral filename. Private PDFs, OCR strings and issuer-level values are
excluded from this repository.

| Measure | Observed |
| --- | ---: |
| Files / pages examined | 4 / 24 |
| Total extraction wall time | 74.434 seconds |
| OCR route / native candidate route | 24 / 0 |
| Correct scope / abstention / incorrect scope | 3 / 1 / 0 |
| Candidate rows across all fields | 18 |
| Exact total-assets cells returned on page five | 0 / 8 |

The last check used the two displayed years of the total-assets row on each
visually inspected financial-position statement. A hit requires a complete,
correct number under the assets label on that page. Missing candidates count
as misses. In three documents there was no assets candidate on that page.
In the fourth, the fragments did not represent the printed totals. This small
post-hoc check is **not** a general character accuracy score. Do not use these
OCR numbers directly for ratios, valuation or inference. Read the original
row, year, sign, currency and scale before accepting any figure.

This is a convenience sample from the maintainer's research collection.
One review pass was performed without independent annotation. The sample
does not validate English-language Egyptian filings. A page taking the OCR
route may have an unusable text layer. The source documents are not packaged.

## Repeating the procedure

Install the development dependencies and the Linux restricted-worker
prerequisites described in the [worker guide](CELL_OCR.md). Keep a private CSV
outside the repository with columns `path,statement_type`. Use paths relative
to that CSV and assign either `standalone` or `consolidated` after checking
each source. Run `python tools/report_benchmark.py /path/to/manifest.csv`.
The tool rejects duplicate file hashes and reports aggregate timings, routes,
candidate counts and scope agreement. The visual numeric comparison must be
performed separately. Retain source hashes and reference annotations privately.
Any new corpus is a new experiment.

## Label matching microbenchmark

Three single calls to `analysis.candidates(['Note on the accounts\nTotal assets 123 456\n' * 1000])`
using Python 3.12 on the same Linux host gave median elapsed times of 674 ms
before and 23.4 ms after precomputing the normalized label list. This measures
2,000 synthetic lines in memory, excluding imports, rendering and OCR.
