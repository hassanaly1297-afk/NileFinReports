# NileFinReports

Research financial statements in a local workspace. Start with a demo, trace
a reported value back to its filing, then decide what belongs in your dataset.

[Source and installation](https://github.com/hassanaly1297-afk/NileFinReports) · [العربية](https://github.com/hassanaly1297-afk/NileFinReports/blob/main/README_AR.md) · [Releases](https://github.com/hassanaly1297-afk/NileFinReports/releases)

**RC16 archive:** [Zenodo DOI 10.5281/zenodo.25457650](https://doi.org/10.5281/zenodo.25457650). [All versions](https://doi.org/10.5281/zenodo.25454173) · [RC15 archive](https://doi.org/10.5281/zenodo.25454174).

## New researcher workflow

[Report-to-panel guide (RC16)](WORKFLOW_RC16.md): select a folder, confirm report identity, extract candidates, review and export. The previous RC15 archive remains separately citable.

## Try the demo

With Python 3.11+ in a fresh virtual environment, run these commands from the extracted source directory.

```sh
python -m pip install .
nilefin workspace my-demo --demo
```

Open http://127.0.0.1:8765 and follow **Global facts**. Search for AAPL and
the exact concept `revenue`. Compare the period end and filing date before
exporting. The included 176 figures come from public SEC filings for four
issuers. The Egyptian registry in the demo uses synthetic examples.


[Browser test and screenshot artifacts](https://github.com/hassanaly1297-afk/NileFinReports/actions/workflows/package.yml) are available from the browser-smoke job in each completed build.

## How records move through the system

| Stage | Implementation | Review boundary |
| --- | --- | --- |
| Register a file | collection.py hashes the PDF and tracks locations | A matching filename is a suggestion |
| Read a page | secure_pdf.py uses native candidates or restricted OCR on Linux | Inspect page, period and units |
| Review a cell | reviewdb.py keeps decisions and revisions | Record the evidence and reviewer |
| Analyze facts | globaldb.py stores dated rows separately | Check currency, filing date and scope |
| Export | CLI or read-only browser view | Preserve the original source reference |

### Documentation

- [User guide](USAGE.md), [Arabic guide](AR.md), [Egyptian catalog](RESEARCH_CATALOG.md)
- [Human review](HUMAN_REVIEW.md), [Cell OCR](CELL_OCR.md), [Benchmark](BENCHMARK.md)
- [Analytics](ANALYTICS.md), [SEC data edition](SEC_DATA_EDITION.md), [Quarterly data](SEC_QUARTER_CONTINUATION.md)
- [Developer guide](DEVELOPERS.md), [Authentication and credentials](AUTHENTICATION.md), [Threat model](THREAT_MODEL.md)
- [Acceptance matrix](ACCEPTANCE_MATRIX.md), [Verification](VERIFICATION.md), [Release notes](RELEASE_NOTES.md), [Publishing](PUBLISH.md)
- [Checkpoint continuation](CHECKPOINT_CONTINUATION.md), [External completion](EXTERNAL_COMPLETION.md)

## Troubleshooting

- **Workspace already exists** — remove the `--demo` flag on restart. Choose a new directory for a fresh demo.
- **No facts returned** — remove the as-of date and use the exact concept name. A filing published later than the cutoff is excluded.
- **OCR unavailable** — check `tesseract --list-langs`, the optional dependencies and the operating system. Keep untrusted files out of trusted mode.
- **Do I need an API key?** Core workflows work offline. Keep the dashboard on loopback.
- **Can I cite the data?** Cite the software release and each original source separately. Review [citation metadata](https://github.com/hassanaly1297-afk/NileFinReports/blob/main/CITATION.cff).
