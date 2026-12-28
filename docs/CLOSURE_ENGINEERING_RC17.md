# RC17 closure engineering — verified scope, no stable designation

This continuation starts from b1ec70e7111cc01f0b239edabcf63043da0ca368.
Use the acceptance matrix and CI evidence; no pass should be inferred merely
from a build or synthetic test.

## Workspace snapshots and migration

Stop the local workspace before making a backup. The native launcher offers
Backup and Restore copy. Restore always creates a new directory; the old
workspace and PDFs are untouched. The backup contains the three SQLite files,
managed imported PDFs and supported settings. A SHA-256 manifest and SQLite
integrity checks verify each entry. External folders are **not copied**;
restore their files separately, and explicitly reselect the authorized
folder. Existing records and original file fingerprints stay intact.
For script users:

    nilefin backup-workspace /path/workspace /path/new-backup
    nilefin verify-workspace-backup /path/new-backup
    nilefin restore-workspace /path/new-backup /path/new-restored-workspace
    nilefin workspace /path/new-restored-workspace

Migration acceptance harness uses actual RC16 and prior RC17 source code in
an isolated fixture directory, then checks preserved identity and review values,
PDF fingerprint and schema migration on the new version. This is not a test on
the user's private research files. Do not uninstall or delete the former
workspace before checking the restored copy.

## Public discovery by company identity

The search interface can use registry links, explicit disclosure pages, or
company/year provider queries. SEC EDGAR requires a real contact email in
the local environment variable `NILEFIN_SEC_CONTACT` (fair access); annual
filing links are commonly HTML and scopes remain unverified. Brave web search
requires `NILEFIN_BRAVE_API_KEY`, configured as a local environment variable
and sent to its official HTTPS API only as an authentication header.
No keys are included with the application. Provider terms, rate limits and
fees may apply; use an authorized key. Only explicit search sends search terms,
never local PDFs or financial values. Candidate URLs remain unverified;
download/import remains subject to safe network and PDF validation.

Official API guidance:
- https://www.sec.gov/search-filings/edgar-application-programming-interfaces
- https://api-dashboard.search.brave.com/documentation/services/web-search

## Financial models

Extended financial model calculations are available through
`nilefin financial-models <inputs.json>`, with explicit comparable annual
inputs, formula, unit and model source output. They do not create missing
figures, infer market prices, or upgrade raw extracted candidates to approved
data. Ordinary-income/ordinary-equity conditions for EPS and P/B, explicit
period length for efficiency days, prior period values for averages,
and sector restrictions for Altman/Beneish are required. Beneish is the
eight-factor screening implementation including the cash-flow accrual
definition in Beneish, Lee & Nichols (2013), not proof of manipulation.
Canonical panel/batch identifiers remain machine readable. Examples and
financial model tests are explicitly synthetic.

## Package scope

Candidate builds for Windows, Linux and macOS use independent workflows;
only a successful extracted-package test validates a specific build.
Windows one-click launcher is a native non-shell executable with a fallback
script. Linux/macOS candidate bundles require installed system OCR; macOS is
not notarized. Do not disable platform security. A Windows desktop or
installer test is separate from server-runner browser acceptance.
