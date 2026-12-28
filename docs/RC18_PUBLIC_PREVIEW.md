# NileFinReports 2.0.0rc18 — Public Research Preview

This version is a research prerelease, not a production or accuracy certification. The exact commit, package checksums and actual final test results must be attached to the GitHub release; results of earlier commits do not certify a new build.

## Scope and evidence inherited from RC17

The verified RC17 baseline was commit `007383ad21b8fe395d4b4b8ee42d5720f991ef74`. Its local evidence: 550 tests passed; 86.51% line and 74.28% branch coverage; 44 indicators tested; 18/18 selected development values across three genuine reports; 43 browser screenshots. This is not an independent OCR benchmark. PyPI and OSV dependency audits passed with the unpublished project itself unindexed; Bandit retained nine low findings and zero medium/high. Exact Windows candidate integrity and browser checks passed, but native binary CVE analysis was incomplete. New RC18 final checks are separate.

## Changes prepared for RC18

- Pillow-free declared dependencies and bounded raster pipeline; layout-aware financial extraction produces candidates only, never automatic approvals.
- Local-first Arabic/English UI, persistent locale, safer literal locale cookie and local-only redirects with opaque server-generated result identifiers (request-derived filters stay in bounded server memory).
- Reviewed Excel batch results, models, multi-year research cases and verified backup/restore copies.
- Registry and disclosure link discovery; SEC requires a contact email, Brave requires an authorized API key. General discovery and independent real-site acceptance remain incomplete.
- Native Windows one-click launcher and bundled OCR were tested on the preceding build runner. No native bundle is approved for publication until its own native CVE assessment and package-specific checks pass.

## Use safely

Use a fresh workspace or a verified backup of older workspaces. Review all numbers and their page, unit, period and scope against the source. Do not process untrusted PDFs in trusted OCR mode; the restricted worker is Linux-specific. Keep the server on loopback. Do not share reports, databases or credentials. See [security](../SECURITY.md), [usage](USAGE.md), [Arabic guide](../README_AR.md), [roadmap](../ROADMAP_TO_STABLE.md), and [continuation](CLOSURE_ENGINEERING_RC17.md).

## Release criteria

Source wheel/sdist: exact-commit package installation, dependency and static security checks, reviewed CodeQL findings, browser workflow and regression checks. Executable assets are independently gated on native CVE review and exact extracted archive tests. Stable additionally requires held-out OCR validation, real general discovery, complete localization, installation and upgrade acceptance on supported platforms, and independently validated financial/research workflows. Neither a passing CI run nor the prior development pilot alone establishes Stable.
